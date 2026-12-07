"""Aislamiento por empresa: `company_id` en cada incidente (#510)."""

import pytest
from rest_framework.test import APIClient

from incidents.models import Escalation, Incident, Status
from tests.test_auth import AGENTE, jwt_on, token  # noqa: F401 (jwt_on es fixture autouse)

pytestmark = pytest.mark.django_db
URL = "/api/incidents/v1/incidents/"
ESCALATIONS = "/api/incidents/v1/escalations/"


@pytest.fixture(autouse=True)
def base_compartida(jwt_on, settings):  # noqa: F811
    # Sin EMPRESA_ID fijo el servicio acepta tokens de varias empresas en la misma base.
    settings.EMPRESA_ID = ""


def client(empresa, sub="usr-marta", permisos=AGENTE):
    api = APIClient()
    api.credentials(
        HTTP_AUTHORIZATION=f"Bearer {token(sub=sub, permisos=permisos, empresa=empresa)}"
    )
    return api


def incidente(company_id, **extra):
    return Incident.objects.create(
        title="Falla",
        impact="medio",
        urgency="media",
        reported_by="usr-ana",
        company_id=company_id,
        **extra,
    )


@pytest.fixture
def ajeno():
    incident = incidente("empresa-b")
    Escalation.objects.create(incident=incident, level=2, reason="x", escalated_by="usr-b")
    return incident


def test_lista_solo_la_empresa_del_token(ajeno):
    propio = incidente("empresa-a")
    response = client("empresa-a").get(URL)
    assert [item["id"] for item in response.json()["results"]] == [propio.pk]
    assert response.json()["results"][0]["company_id"] == "empresa-a"


@pytest.mark.parametrize(
    ("method", "path", "data"),
    [
        ("get", "", None),
        ("patch", "", {"title": "cambiado"}),
        ("get", "history/", None),
        ("post", "escalate/", {"reason": "urgente"}),
    ],
)
def test_otra_empresa_da_404(ajeno, method, path, data):
    response = getattr(client("empresa-a"), method)(f"{URL}{ajeno.pk}/{path}", data, format="json")
    assert response.status_code == 404
    assert response.json()["codigo"] == "no_encontrado"
    ajeno.refresh_from_db()
    assert ajeno.title == "Falla"
    assert ajeno.support_level == 1


def test_encuesta_de_otra_empresa_da_404(ajeno):
    Incident.objects.filter(pk=ajeno.pk).update(status=Status.RESOLVED)
    api = client("empresa-a", sub="usr-ana", permisos=["tickets:ver"])
    response = api.post(f"{URL}{ajeno.pk}/survey/", {"rating": 5}, format="json")
    assert response.status_code == 404


def test_escalamientos_de_otra_empresa_no_se_ven(ajeno):
    assert client("empresa-a").get(ESCALATIONS).json()["count"] == 0
    escalation = ajeno.escalations.get()
    response = client("empresa-a").post(f"{ESCALATIONS}{escalation.pk}/mark-called/")
    assert response.status_code == 404
    assert client("empresa-b").get(ESCALATIONS).json()["count"] == 1


def test_crear_toma_la_empresa_del_token_y_no_del_cuerpo():
    api = client("empresa-a", sub="usr-ana", permisos=["tickets:ver"])
    response = api.post(
        URL,
        {"title": "VPN", "impact": "medio", "urgency": "media", "company_id": "empresa-b"},
        format="json",
    )
    assert response.status_code == 201
    assert response.json()["company_id"] == "empresa-a"
    assert Incident.objects.get().company_id == "empresa-a"


def test_company_id_no_se_puede_editar():
    propio = incidente("empresa-a")
    response = client("empresa-a").patch(
        f"{URL}{propio.pk}/", {"company_id": "empresa-b"}, format="json"
    )
    assert response.status_code == 200
    propio.refresh_from_db()
    assert propio.company_id == "empresa-a"


def test_mismo_evento_en_dos_empresas_no_se_mezcla():
    incidente("empresa-b", source_event_id="evt-1")
    response = client("empresa-a").get(URL, {"source_event_id": "evt-1"})
    assert all(item["company_id"] == "empresa-a" for item in response.json()["results"])


def test_con_empresa_del_stack_rechaza_tokens_de_otra(settings):
    settings.EMPRESA_ID = "empresa-a"
    response = client("empresa-b").get(URL)
    assert response.status_code == 401
    assert response.json()["codigo"] == "token_invalido"


def test_sin_jwt_usa_la_empresa_del_stack(settings):
    settings.JWT_AUTH_ENABLED = False
    settings.EMPRESA_ID = "empresa-a"
    incidente("empresa-b")
    response = APIClient().post(
        URL,
        {"title": "VPN", "impact": "medio", "urgency": "media", "reported_by": "u1"},
        format="json",
    )
    assert response.json()["company_id"] == "empresa-a"
    assert APIClient().get(URL).json()["count"] == 1
