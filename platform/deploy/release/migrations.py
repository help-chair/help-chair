"""Migraciones compatibles con el rollback (#372).

Un `helm rollback` regresa las imágenes, no la base de datos: la versión anterior (N-1)
arranca sobre el esquema que dejó la versión nueva (N). Este script revisa las migraciones
de Django y marca las operaciones con las que N-1 ya no podría leer o escribir.
La política completa está en docs/runbooks/migraciones-compatibles.md.

Uso (desde la raíz del repositorio o desde un servicio):

  python3 platform/deploy/release/migrations.py --base origin/develop
  python3 platform/deploy/release/migrations.py --base v1.0.0 services/requests
  python3 platform/deploy/release/migrations.py services/requests/peticiones/migrations/0006_x.py

Con --base solo revisa las migraciones que se agregaron desde esa referencia de git; sin
--base revisa todas las que estén versionadas en las rutas indicadas (por omisión, services).

Sale con 1 si alguna operación rompe a N-1 y su archivo no la justifica con un comentario
`# migracion-destructiva: <motivo e issue>`; con 2 si no puede leer git o un archivo.
"""

from __future__ import annotations

import argparse
import ast
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

POLITICA = "docs/runbooks/migraciones-compatibles.md"
JUSTIFICACION = re.compile(r"#\s*migraci[oó]n-destructiva:\s*(\S.*)", re.IGNORECASE)

BLOQUEA = "bloquea"
REVISAR = "revisar"

# Operaciones que dejan a N-1 sin una columna o tabla que su código todavía usa.
DESTRUCTIVAS = {
    "RemoveField": "N-1 todavía lee y escribe esa columna",
    "DeleteModel": "N-1 todavía usa esa tabla",
    "RenameField": "N-1 busca la columna con el nombre anterior",
    "RenameModel": "N-1 busca la tabla con el nombre anterior",
    "AlterModelTable": "N-1 busca la tabla con el nombre anterior",
}

# Operaciones que pueden ser compatibles o no: el script no lo puede saber, una persona sí.
PARA_REVISAR = {
    "AlterField": "puede cambiar el tipo, acortar la columna o volverla obligatoria",
    "RunSQL": "SQL libre: confirma que N-1 siga funcionando con el resultado",
    "RunPython": "migración de datos: confirma que N-1 entienda los datos nuevos",
    "AddConstraint": "N-1 podría escribir datos que la restricción nueva rechaza",
    "AlterUniqueTogether": "N-1 podría escribir datos que la restricción nueva rechaza",
}

# Argumentos posicionales de cada operación, para leerlos igual que los nombrados.
POSICIONALES = {
    "AddField": ("model_name", "name", "field"),
    "AlterField": ("model_name", "name", "field"),
    "RemoveField": ("model_name", "name"),
    "RenameField": ("model_name", "old_name", "new_name"),
    "CreateModel": ("name", "fields"),
    "DeleteModel": ("name",),
    "RenameModel": ("old_name", "new_name"),
    "AlterModelTable": ("name", "table"),
    "RunPython": ("code", "reverse_code"),
    "RunSQL": ("sql", "reverse_sql"),
    "SeparateDatabaseAndState": ("database_operations", "state_operations"),
}


@dataclass(frozen=True)
class Hallazgo:
    archivo: str
    linea: int
    nivel: str
    operacion: str
    objeto: str
    motivo: str
    justificada: bool = False

    def texto(self) -> str:
        nivel = "justificada" if self.justificada else self.nivel
        objeto = f" {self.objeto}" if self.objeto else ""
        return f"  [{nivel}] {self.archivo}:{self.linea}  {self.operacion}{objeto}: {self.motivo}"


def _nombre(func: ast.expr) -> str:
    if isinstance(func, ast.Attribute):
        return func.attr
    if isinstance(func, ast.Name):
        return func.id
    return ""


def _argumentos(llamada: ast.Call) -> dict[str, ast.expr]:
    nombres = POSICIONALES.get(_nombre(llamada.func), ())
    args = dict(zip(nombres, llamada.args))
    args.update({kw.arg: kw.value for kw in llamada.keywords if kw.arg})
    return args


def _texto(nodo: ast.expr | None) -> str:
    if isinstance(nodo, ast.Constant) and isinstance(nodo.value, str):
        return nodo.value
    return "?"


def _es_verdadero(nodo: ast.expr | None) -> bool:
    return isinstance(nodo, ast.Constant) and nodo.value is True


def _operaciones(arbol: ast.Module) -> list[ast.Call]:
    """Elementos de `operations = [...]` dentro de la clase Migration."""
    for clase in (n for n in arbol.body if isinstance(n, ast.ClassDef)):
        for sentencia in clase.body:
            if (
                isinstance(sentencia, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "operations" for t in sentencia.targets)
                and isinstance(sentencia.value, (ast.List, ast.Tuple))
            ):
                return [e for e in sentencia.value.elts if isinstance(e, ast.Call)]
    return []


def _lista(nodo: ast.expr | None) -> list[ast.Call]:
    if isinstance(nodo, (ast.List, ast.Tuple)):
        return [e for e in nodo.elts if isinstance(e, ast.Call)]
    return []


def _modelos_nuevos(operaciones: list[ast.Call]) -> set[str]:
    nuevos = set()
    for op in operaciones:
        if _nombre(op.func) == "CreateModel":
            nuevos.add(_texto(_argumentos(op).get("name")).lower())
    return nuevos


def _revisar_add_field(args: dict[str, ast.expr], nuevos: set[str]) -> str | None:
    """Motivo por el que el AddField rompe a N-1, o None si es compatible."""
    if _texto(args.get("model_name")).lower() in nuevos:
        return None  # tabla creada en esta misma migración: N-1 no la usa
    campo = args.get("field")
    if not isinstance(campo, ast.Call):
        return None
    if _nombre(campo.func).endswith("ManyToManyField"):
        return None  # crea una tabla intermedia, no toca la del modelo
    opciones = {kw.arg: kw.value for kw in campo.keywords if kw.arg}
    if _es_verdadero(opciones.get("null")) or "db_default" in opciones:
        return None
    return (
        "columna NOT NULL sin db_default: N-1 no la conoce y sus INSERT fallan "
        "(usa null=True o db_default=...)"
    )


def _revisar_operaciones(
    operaciones: list[ast.Call], nuevos: set[str], funciones: set[str]
) -> list[tuple[int, str, str, str, str]]:
    """(línea, nivel, operación, objeto, motivo) de cada operación que afecta a N-1.

    `nuevos` son los modelos creados en la misma migración y `funciones`, las funciones
    definidas en el archivo (pueden armar cualquier operación).
    """
    encontrados = []
    for op in operaciones:
        nombre = _nombre(op.func)
        args = _argumentos(op)
        modelo = _texto(args.get("model_name"))
        if nombre == "SeparateDatabaseAndState":
            # Solo database_operations toca la base; state_operations cambia el estado de Django.
            internas = _lista(args.get("database_operations"))
            encontrados += _revisar_operaciones(
                internas, nuevos | _modelos_nuevos(internas), funciones
            )
        elif nombre in DESTRUCTIVAS:
            if nombre in {"RemoveField", "RenameField"}:
                campo = _texto(args.get("name") or args.get("old_name"))
                objeto = f"{modelo}.{campo}"
            else:
                objeto = _texto(args.get("name") or args.get("old_name"))
            encontrados.append((op.lineno, BLOQUEA, nombre, objeto, DESTRUCTIVAS[nombre]))
        elif nombre == "AddField":
            motivo = _revisar_add_field(args, nuevos)
            if motivo:
                objeto = f"{modelo}.{_texto(args.get('name'))}"
                encontrados.append((op.lineno, BLOQUEA, nombre, objeto, motivo))
        elif nombre in PARA_REVISAR:
            tabla = modelo if nombre != "AlterUniqueTogether" else _texto(args.get("name"))
            if tabla.lower() in nuevos:
                continue  # tabla creada en esta misma migración: N-1 no escribe en ella
            motivo = PARA_REVISAR[nombre]
            if nombre == "RunPython" and "reverse_code" not in args:
                motivo += "; además no tiene reverse_code"
            objeto = f"{modelo}.{_texto(args.get('name'))}" if nombre == "AlterField" else ""
            encontrados.append((op.lineno, REVISAR, nombre, objeto, motivo))
        elif isinstance(op.func, ast.Name) and nombre in funciones:
            # Una función del propio archivo que arma la operación: el script no ve qué hace.
            motivo = "operación armada por una función del archivo: revisa qué hace en la base"
            encontrados.append((op.lineno, REVISAR, f"{nombre}()", "", motivo))
    return encontrados


def revisar_archivo(ruta: Path, nombre: str | None = None) -> list[Hallazgo]:
    """Hallazgos de un archivo de migración. `nombre` es como se muestra en el reporte."""
    fuente = ruta.read_text(encoding="utf-8")
    arbol = ast.parse(fuente, filename=str(ruta))
    justificada = bool(JUSTIFICACION.search(fuente))
    operaciones = _operaciones(arbol)
    funciones = {n.name for n in arbol.body if isinstance(n, ast.FunctionDef)}
    nombre = nombre or str(ruta)
    return [
        Hallazgo(nombre, linea, nivel, op, objeto, motivo, justificada and nivel == BLOQUEA)
        for linea, nivel, op, objeto, motivo in _revisar_operaciones(
            operaciones, _modelos_nuevos(operaciones), funciones
        )
    ]


def _git(raiz: Path, *args: str) -> list[str]:
    salida = subprocess.run(
        ["git", "-C", str(raiz), *args], capture_output=True, text=True, check=True
    ).stdout
    return [linea for linea in salida.splitlines() if linea.strip()]


def _patron(raiz: Path, ruta: Path) -> str:
    relativa = ruta.resolve().relative_to(raiz).as_posix()
    prefijo = "" if relativa == "." else f"{relativa}/"
    return f":(glob){prefijo}**/migrations/[0-9]*.py"


def migraciones(rutas: list[Path], base: str | None) -> list[tuple[Path, str]]:
    """(ruta en disco, nombre a mostrar) de las migraciones que hay que revisar."""
    archivos = [(r, str(r)) for r in rutas if r.is_file()]
    carpetas = [r for r in rutas if not r.is_file()]
    if not carpetas:
        return archivos
    inicio = carpetas[0] if carpetas[0].is_dir() else Path.cwd()
    raiz = Path(_git(inicio, "rev-parse", "--show-toplevel")[0]).resolve()
    patrones = [_patron(raiz, c) for c in carpetas]
    if base:
        nombres = _git(
            raiz, "diff", "--name-only", "--diff-filter=A", f"{base}...HEAD", "--", *patrones
        )
    else:
        nombres = _git(raiz, "ls-files", "--", *patrones)
    return archivos + [(raiz / n, n) for n in sorted(set(nombres))]


def reporte(hallazgos: list[Hallazgo], revisadas: int, base: str | None) -> tuple[str, int]:
    bloquean = [h for h in hallazgos if h.nivel == BLOQUEA]
    pendientes = [h for h in bloquean if not h.justificada]
    revisar = [h for h in hallazgos if h.nivel == REVISAR]
    desde = f" agregadas desde {base}" if base else ""
    lineas = [f"Migraciones revisadas{desde}: {revisadas}"]
    if hallazgos:
        lineas += [h.texto() for h in hallazgos]
    lineas.append(
        f"Rompen el rollback a N-1: {len(bloquean)} "
        f"({len(bloquean) - len(pendientes)} justificadas). Para revisar a mano: {len(revisar)}."
    )
    if pendientes:
        lineas.append(
            f"Divide el cambio en dos versiones (ver {POLITICA}) o, si no hay otra salida, "
            "justifícalo en la migración con '# migracion-destructiva: <motivo e issue>'."
        )
    return "\n".join(lineas), 1 if pendientes else 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument(
        "--base", default="", help="referencia de git (rama o etiqueta de la versión anterior)"
    )
    p.add_argument(
        "rutas", nargs="*", type=Path, help="carpetas o archivos (por omisión, services)"
    )
    args = p.parse_args(argv)
    rutas = args.rutas or [Path("services")]
    base = args.base.strip() or None
    try:
        archivos = migraciones(rutas, base)
        hallazgos = [h for ruta, nombre in archivos for h in revisar_archivo(ruta, nombre)]
    except subprocess.CalledProcessError as error:
        print(f"No se pudo consultar git: {error.stderr.strip() or error}", file=sys.stderr)
        return 2
    except (OSError, SyntaxError, ValueError) as error:
        print(f"No se pudo revisar una migración: {error}", file=sys.stderr)
        return 2
    texto, codigo = reporte(hallazgos, len(archivos), base)
    print(texto)
    return codigo


if __name__ == "__main__":
    sys.exit(main())
