"""La API de Eventos responde en la ruta pública (/api/events/v1) y en la directa (/api/v1).

El esquema OpenAPI y Swagger UI también se publican bajo /api/events/v1/, el único prefijo que el
ingress envía a Eventos.
"""

import pytest
from django.urls import resolve, reverse
from drf_spectacular.generators import SchemaGenerator
from rest_framework.test import APIClient


def test_both_routes_resolve_to_same_view():
    publica = resolve("/api/events/v1/events")
    directa = resolve("/api/v1/events")
    assert publica.func.cls is directa.func.cls
    assert publica.url_name == directa.url_name == "event-list"


def test_reverse_uses_public_route():
    assert reverse("events:event-list") == "/api/events/v1/events"
    assert reverse("events-direct:event-list") == "/api/v1/events"


def test_schema_does_not_duplicate_routes():
    paths = SchemaGenerator().get_schema(request=None, public=True)["paths"]
    assert "/events" in paths
    assert not [path for path in paths if path.startswith("/api/events/v1")]


@pytest.mark.parametrize("prefix", ["/api/events/v1", "/api"])
def test_the_openapi_schema_is_served_on_both_routes(prefix):
    response = APIClient().get(f"{prefix}/schema/", HTTP_ACCEPT="application/json")

    assert response.status_code == 200
    schema = response.json()
    assert schema["info"]["version"] == "1.3.0"
    assert "/events" in schema["paths"]
    assert not [path for path in schema["paths"] if "schema" in path or "docs" in path]


@pytest.mark.parametrize(
    ("docs", "schema"),
    [("/api/events/v1/docs/", "/api/events/v1/schema/"), ("/api/docs/", "/api/schema/")],
)
def test_swagger_ui_loads_the_schema_from_its_own_prefix(docs, schema):
    response = APIClient().get(docs)

    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/html")
    assert schema in response.content.decode()
