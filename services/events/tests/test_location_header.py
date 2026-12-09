"""La cabecera Location del 201 usa el mismo prefijo por el que llegó la petición.

Desde el gateway (/api/events/v1) debe apuntar a una ruta que el ingress enruta; en llamadas
directas (/api/v1) conserva la ruta interna. En ambos casos lleva al recurso recién creado.
"""

import pytest
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db

PREFIXES = ["/api/events/v1", "/api/v1"]


@pytest.fixture
def admin(jwt_tokens):
    client = APIClient()
    client.credentials(
        HTTP_AUTHORIZATION=(
            f"Bearer {jwt_tokens(role='administrador', permissions=('empresa:configurar',))}"
        )
    )
    return client


def _assert_location_points_to_created(client, response, prefix, collection):
    assert response.status_code == 201, response.content
    location = response["Location"]
    assert location == f"{prefix}/{collection}/{response.json()['id']}"
    fetched = client.get(location)
    assert fetched.status_code == 200
    assert fetched.json()["id"] == response.json()["id"]


@pytest.mark.parametrize("prefix", PREFIXES)
def test_registered_event_location(prefix):
    client = APIClient()
    response = client.post(
        f"{prefix}/events",
        {"origin": "SYSTEM", "title": f"Disco lleno {prefix}", "message": "Sin espacio"},
        format="json",
    )
    _assert_location_points_to_created(client, response, prefix, "events")


@pytest.mark.parametrize("prefix", PREFIXES)
def test_created_service_location(admin, prefix):
    response = admin.post(
        f"{prefix}/services",
        {"code": f"svc{len(prefix)}", "name": "Correo", "importance": "HIGH"},
        format="json",
    )
    _assert_location_points_to_created(admin, response, prefix, "services")


@pytest.mark.parametrize("prefix", PREFIXES)
def test_created_sla_policy_location(admin, prefix):
    response = admin.post(
        f"{prefix}/sla-policies",
        {"priority": "P1", "response_minutes": 15, "resolution_minutes": 120},
        format="json",
    )
    _assert_location_points_to_created(admin, response, prefix, "sla-policies")


@pytest.mark.parametrize("prefix", PREFIXES)
def test_created_recurrence_policy_location(admin, prefix):
    response = admin.post(
        f"{prefix}/recurrence-policies",
        {"threshold_count": 3, "window_days": 7, "action": "CREATE_PROBLEM"},
        format="json",
    )
    _assert_location_points_to_created(admin, response, prefix, "recurrence-policies")


@pytest.mark.parametrize("prefix", PREFIXES)
def test_created_source_location(admin, prefix):
    response = admin.post(
        f"{prefix}/sources",
        {"name": f"Monitoreo {prefix}", "kind": "WEBHOOK"},
        format="json",
    )
    _assert_location_points_to_created(admin, response, prefix, "sources")
