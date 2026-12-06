"""La API de Eventos responde en la ruta pública (/api/events/v1) y en la directa (/api/v1)."""

from django.urls import resolve, reverse
from drf_spectacular.generators import SchemaGenerator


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
