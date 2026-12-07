"""El contrato publicado (contracts/incidents/openapi.yaml) coincide con el código."""

from pathlib import Path

import pytest
import yaml
from drf_spectacular.generators import SchemaGenerator
from drf_spectacular.validation import validate_schema

CONTRACT = Path(__file__).resolve().parents[3] / "contracts" / "incidents" / "openapi.yaml"


def generated_schema():
    return SchemaGenerator().get_schema(request=None, public=True)


def test_el_esquema_generado_es_openapi_valido():
    validate_schema(generated_schema())


def test_el_contrato_publicado_esta_al_dia():
    if not CONTRACT.is_file():
        pytest.skip("Fuera del monorepo no hay contracts/.")
    published = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    generated = yaml.safe_load(yaml.safe_dump(generated_schema()))
    assert published == generated, "Regenera el contrato con `make openapi`."


def test_contrato_v1_con_jwt_en_todas_las_rutas():
    schema = generated_schema()
    assert schema["info"]["version"] == "1.0.0"
    assert schema["components"]["securitySchemes"]["bearerAuth"]["scheme"] == "bearer"
    for path, operations in schema["paths"].items():
        for method, operation in operations.items():
            assert {"bearerAuth": []} in operation["security"], f"{method} {path}"
