"""Migraciones compatibles con el rollback (#372): qué bloquea, qué se revisa y qué pasa."""

import contextlib
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "migrations_check", Path(__file__).parents[1] / "migrations.py"
)
check = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = check  # dataclass necesita el módulo registrado
SPEC.loader.exec_module(check)

CABECERA = "from django.db import migrations, models\n\n\n"


def migracion(operaciones: str, extra: str = "") -> str:
    cuerpo = textwrap.indent(textwrap.dedent(operaciones).strip(), " " * 8)
    return (
        CABECERA
        + textwrap.dedent(extra)
        + "class Migration(migrations.Migration):\n"
        + '    dependencies = [("peticiones", "0005_satisfaction_survey")]\n\n'
        + "    operations = [\n"
        + cuerpo
        + "\n    ]\n"
    )


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def escribir(self, contenido: str, nombre: str = "0006_cambio.py") -> Path:
        ruta = self.dir / nombre
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(contenido, encoding="utf-8")
        return ruta

    def hallazgos(self, operaciones: str, extra: str = ""):
        return check.revisar_archivo(self.escribir(migracion(operaciones, extra)))

    def correr(self, *args: str) -> tuple[int, str]:
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida), contextlib.redirect_stderr(salida):
            codigo = check.main(list(args))
        return codigo, salida.getvalue()


class AddFieldTest(Base):
    def test_columna_obligatoria_sin_db_default_bloquea(self):
        (h,) = self.hallazgos(
            'migrations.AddField(model_name="catalogitem", name="icon", '
            'field=models.CharField(default="caja", max_length=40)),'
        )
        self.assertEqual(
            (h.nivel, h.operacion, h.objeto), (check.BLOQUEA, "AddField", "catalogitem.icon")
        )
        self.assertIn("db_default", h.motivo)
        self.assertEqual(h.linea, 8)

    def test_sin_default_y_con_argumentos_posicionales_tambien_bloquea(self):
        (h,) = self.hallazgos('migrations.AddField("catalogitem", "orden", models.IntegerField()),')
        self.assertEqual((h.nivel, h.objeto), (check.BLOQUEA, "catalogitem.orden"))

    def test_nullable_o_con_db_default_es_compatible(self):
        self.assertEqual(
            self.hallazgos(
                """
                migrations.AddField(model_name="catalogitem", name="a", field=models.TextField(null=True)),
                migrations.AddField(model_name="catalogitem", name="b", field=models.CharField(db_default="x", max_length=5)),
                """
            ),
            [],
        )

    def test_modelo_nuevo_y_many_to_many_no_bloquean(self):
        self.assertEqual(
            self.hallazgos(
                """
                migrations.CreateModel(name="Etiqueta", fields=[("id", models.BigAutoField(primary_key=True))]),
                migrations.AddField(model_name="etiqueta", name="nombre", field=models.CharField(max_length=40)),
                migrations.AddConstraint(model_name="etiqueta", constraint=models.UniqueConstraint(fields=["nombre"], name="u")),
                migrations.AddField(model_name="catalogitem", name="etiquetas", field=models.ManyToManyField(to="peticiones.etiqueta")),
                """
            ),
            [],
        )


class DestructivasTest(Base):
    def test_cada_operacion_destructiva_bloquea(self):
        hallazgos = self.hallazgos(
            """
            migrations.RemoveField(model_name="catalogitem", name="description"),
            migrations.DeleteModel(name="Viejo"),
            migrations.RenameField("servicerequest", "titulo", "title"),
            migrations.RenameModel(old_name="Peticion", new_name="ServiceRequest"),
            migrations.AlterModelTable(name="catalogitem", table="catalogo"),
            """
        )
        self.assertEqual(
            [(h.nivel, h.operacion, h.objeto) for h in hallazgos],
            [
                (check.BLOQUEA, "RemoveField", "catalogitem.description"),
                (check.BLOQUEA, "DeleteModel", "Viejo"),
                (check.BLOQUEA, "RenameField", "servicerequest.titulo"),
                (check.BLOQUEA, "RenameModel", "Peticion"),
                (check.BLOQUEA, "AlterModelTable", "catalogitem"),
            ],
        )

    def test_separate_database_and_state_solo_revisa_la_base(self):
        hallazgos = self.hallazgos(
            """
            migrations.SeparateDatabaseAndState(
                state_operations=[migrations.RemoveField(model_name="catalogitem", name="description")],
                database_operations=[migrations.RunSQL("ALTER INDEX a RENAME TO b", reverse_sql="...")],
            ),
            """
        )
        self.assertEqual([(h.nivel, h.operacion) for h in hallazgos], [(check.REVISAR, "RunSQL")])


class ParaRevisarTest(Base):
    def test_alter_field_run_sql_y_run_python_se_revisan_sin_bloquear(self):
        hallazgos = self.hallazgos(
            """
            migrations.AlterField(model_name="catalogitem", name="name", field=models.CharField(max_length=60)),
            migrations.RunSQL("UPDATE peticiones_catalogitem SET is_active = true"),
            migrations.RunPython(llenar),
            migrations.RunPython(llenar, reverse_code=migrations.RunPython.noop),
            """,
            extra="def llenar(apps, schema_editor):\n    pass\n\n\n",
        )
        self.assertEqual(
            [(h.nivel, h.operacion, h.objeto) for h in hallazgos],
            [
                (check.REVISAR, "AlterField", "catalogitem.name"),
                (check.REVISAR, "RunSQL", ""),
                (check.REVISAR, "RunPython", ""),
                (check.REVISAR, "RunPython", ""),
            ],
        )
        self.assertIn("reverse_code", hallazgos[2].motivo)
        self.assertNotIn("reverse_code", hallazgos[3].motivo)

    def test_operacion_armada_por_una_funcion_del_archivo_se_revisa(self):
        (h,) = self.hallazgos(
            'renombrar("a", "b"),',
            extra='def renombrar(viejo, nuevo):\n    return migrations.RunSQL(f"-- {viejo} {nuevo}")\n\n\n',
        )
        self.assertEqual((h.nivel, h.operacion), (check.REVISAR, "renombrar()"))

    def test_operacion_importada_de_django_no_se_marca(self):
        contenido = migracion('CreateExtension("timescaledb"),').replace(
            CABECERA,
            CABECERA.strip()
            + "\nfrom django.contrib.postgres.operations import CreateExtension\n\n\n",
        )
        self.assertEqual(check.revisar_archivo(self.escribir(contenido)), [])


class MainTest(Base):
    def test_destructiva_sin_justificar_falla_y_explica_que_hacer(self):
        ruta = self.escribir(migracion('migrations.DeleteModel(name="Viejo"),'))
        codigo, salida = self.correr(str(ruta))
        self.assertEqual(codigo, 1)
        self.assertIn("[bloquea]", salida)
        self.assertIn(check.POLITICA, salida)

    def test_justificada_pasa_y_queda_en_el_reporte(self):
        ruta = self.escribir(
            "# migracion-destructiva: se respalda antes; el rollback de v2.0.0 es restaurar (#999)\n"
            + migracion('migrations.DeleteModel(name="Viejo"),')
        )
        codigo, salida = self.correr(str(ruta))
        self.assertEqual(codigo, 0)
        self.assertIn("[justificada]", salida)
        self.assertIn("1 justificadas", salida)

    def test_solo_revisar_no_falla(self):
        ruta = self.escribir(migracion('migrations.RunSQL("SELECT 1"),'))
        codigo, salida = self.correr(str(ruta))
        self.assertEqual(codigo, 0)
        self.assertIn("Para revisar a mano: 1", salida)

    def test_archivo_invalido_sale_con_2(self):
        ruta = self.escribir("class Migration(:\n")
        codigo, salida = self.correr(str(ruta))
        self.assertEqual(codigo, 2)
        self.assertIn("No se pudo revisar", salida)


class GitTest(Base):
    """Con --base solo cuentan las migraciones agregadas desde esa referencia."""

    def git(self, *args: str) -> None:
        entorno = dict(
            os.environ,
            GIT_AUTHOR_NAME="ci",
            GIT_AUTHOR_EMAIL="ci@example.invalid",
            GIT_COMMITTER_NAME="ci",
            GIT_COMMITTER_EMAIL="ci@example.invalid",
        )
        subprocess.run(
            ["git", "-C", str(self.dir), *args], check=True, capture_output=True, env=entorno
        )

    def setUp(self):
        super().setUp()
        self.git("init", "-q")
        # Una migración destructiva que ya estaba en la versión anterior.
        self.escribir(
            migracion('migrations.DeleteModel(name="Viejo"),'),
            "services/requests/peticiones/migrations/0002_viejo.py",
        )
        self.git("add", ".")
        self.git("commit", "-q", "-m", "versión anterior")
        self.git("tag", "v1.0.0")

    def test_ignora_lo_que_ya_estaba_en_la_version_anterior(self):
        self.escribir(
            migracion('migrations.AddField("catalogitem", "a", models.TextField(null=True)),'),
            "services/requests/peticiones/migrations/0003_compatible.py",
        )
        self.escribir("# no es migración\n", "services/requests/peticiones/migrations/__init__.py")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "versión nueva")
        codigo, salida = self.correr("--base", "v1.0.0", str(self.dir / "services"))
        self.assertEqual(codigo, 0, salida)
        self.assertIn("agregadas desde v1.0.0: 1", salida)

    def test_marca_la_nueva_y_respeta_la_ruta(self):
        self.escribir(
            migracion('migrations.RemoveField("catalogitem", "description"),'),
            "services/requests/peticiones/migrations/0003_quita.py",
        )
        self.escribir(
            migracion('migrations.RenameModel("A", "B"),'),
            "services/events/events/migrations/0020_renombra.py",
        )
        self.git("add", ".")
        self.git("commit", "-q", "-m", "versión nueva")

        codigo, salida = self.correr("--base", "v1.0.0", str(self.dir / "services"))
        self.assertEqual(codigo, 1)
        self.assertIn("services/requests/peticiones/migrations/0003_quita.py:8", salida)
        self.assertIn("services/events/events/migrations/0020_renombra.py", salida)
        self.assertNotIn("0002_viejo", salida)

        codigo, salida = self.correr("--base", "v1.0.0", str(self.dir / "services" / "requests"))
        self.assertEqual(codigo, 1)
        self.assertIn("0003_quita.py", salida)
        self.assertNotIn("0020_renombra", salida)

    def test_referencia_inexistente_sale_con_2(self):
        codigo, salida = self.correr("--base", "v9.9.9", str(self.dir / "services"))
        self.assertEqual(codigo, 2)
        self.assertIn("No se pudo consultar git", salida)


if __name__ == "__main__":
    unittest.main()
