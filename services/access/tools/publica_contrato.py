"""Arma una pagina navegable del contrato, autocontenida.

    make contrato        # -> build/contrato.html

Lee `contracts/access/openapi.yaml`, que se escribe a mano, y lo incrusta en una
pagina de Redoc. La pagina no se versiona: se regenera, para que no exista una
segunda copia del contrato que se pueda quedar atras.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parents[3]
CONTRATO = RAIZ / "contracts" / "access" / "openapi.yaml"
SALIDA = Path(__file__).resolve().parents[1] / "build" / "contrato.html"

PLANTILLA = """<!doctype html>
<html lang="es">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>{titulo}</title>
    <style>body {{ margin: 0; }}</style>
  </head>
  <body>
    <div id="redoc"></div>
    <script src="https://cdn.redoc.ly/redoc/latest/bundles/redoc.standalone.js"></script>
    <script id="contrato" type="application/json">{spec}</script>
    <script>
      Redoc.init(
        JSON.parse(document.getElementById("contrato").textContent),
        {{ hideDownloadButton: false, expandResponses: "200,201" }},
        document.getElementById("redoc"),
      );
    </script>
  </body>
</html>
"""


def main() -> int:
    if not CONTRATO.exists():
        print(f"ERROR: no encuentro {CONTRATO}", file=sys.stderr)
        return 1

    contrato = yaml.safe_load(CONTRATO.read_text(encoding="utf-8"))
    titulo = contrato.get("info", {}).get("title", "Contrato de Accesos")
    version = contrato.get("info", {}).get("version", "")

    # `</script>` dentro del JSON cerraria la etiqueta antes de tiempo.
    spec = json.dumps(contrato, ensure_ascii=False).replace("</", "<\\/")

    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text(PLANTILLA.format(titulo=f"{titulo} {version}", spec=spec), encoding="utf-8")

    operaciones = sum(
        1
        for ruta in contrato.get("paths", {}).values()
        for operacion in ruta.values()
        if isinstance(operacion, dict) and "operationId" in operacion
    )
    print(f"{SALIDA.relative_to(Path.cwd())}: {operaciones} operaciones, {titulo} {version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
