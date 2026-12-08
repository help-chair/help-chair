"""Autenticación con el JWT de Accesos y permisos por operación."""

from datetime import UTC, datetime, timedelta

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from django.test import override_settings
from rest_framework.test import APIClient

from incidents.authentication import _token_backend
from incidents.models import Incident, IncidentHistory, Status

pytestmark = pytest.mark.django_db
URL = "/api/incidents/v1/incidents/"

PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PUBLIC_PEM = (
    PRIVATE_KEY.public_key()
    .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    .decode()
)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)

AGENTE = ["tickets:ver", "tickets:atender", "tickets:escalar"]
USUARIO = ["tickets:ver"]


def token(sub="usr-ana", permisos=USUARIO, empresa="empresa-demo", key=PRIVATE_KEY, **extra):
    now = datetime.now(UTC)
    claims = {
        "sub": sub,
        "empresa": empresa,
        "rol": "agente_n1" if "tickets:atender" in permisos else "usuario",
        "permisos": permisos,
        "token_type": "access",
        "iss": "help-chair-access",
        "iat": now,
        "exp": now + timedelta(minutes=5),
        **extra,
    }
    return jwt.encode(claims, key, algorithm="RS256")


@pytest.fixture(autouse=True)
def jwt_on(settings):
    _token_backend.cache_clear()
    settings.JWT_AUTH_ENABLED = True
    settings.EMPRESA_ID = "empresa-demo"
    settings.SIMPLE_JWT = {
        **settings.SIMPLE_JWT,
        "ALGORITHM": "RS256",
        "VERIFYING_KEY": PUBLIC_PEM,
        "JWK_URL": None,
        "ISSUER": "help-chair-access",
    }
    yield
    _token_backend.cache_clear()


def client(**kwargs):
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {token(**kwargs)}")
    return api


def nuevo(reported_by="usr-ana", **extra):
    return Incident.objects.create(
        title="Falla", impact="medio", urgency="media", reported_by=reported_by, **extra
    )


def test_sin_token_401():
    response = APIClient().get(URL)
    assert response.status_code == 401


@pytest.mark.parametrize(
    "kwargs",
    [
        {"key": OTHER_KEY},
        {"empresa": "otra-empresa"},
        {"exp": datetime.now(UTC) - timedelta(minutes=1)},
        {"permisos": "tickets:ver"},
        {"iss": "otro-emisor"},
    ],
)
def test_token_invalido_401(kwargs):
    assert client(**kwargs).get(URL).status_code == 401


def test_rol_sin_permiso_de_ver_403():
    response = client(permisos=["empresa:configurar"]).get(URL)
    assert response.status_code == 403
    assert response.json()["codigo"] == "permiso_denegado"
    assert "tickets:ver" in response.json()["detalle"]


def test_usuario_final_solo_ve_lo_suyo():
    propio = nuevo("usr-ana")
    ajeno = nuevo("usr-otro")
    api = client(sub="usr-ana")
    ids = [item["id"] for item in api.get(URL).json()["results"]]
    assert ids == [propio.pk]
    assert api.get(f"{URL}{ajeno.pk}/").status_code == 404
    assert api.get(f"{URL}{propio.pk}/history/").status_code == 200


def test_agente_ve_todo():
    nuevo("usr-ana")
    nuevo("usr-otro")
    assert client(sub="usr-marta", permisos=AGENTE).get(URL).json()["count"] == 2


def test_usuario_final_registra_a_su_nombre():
    api = client(sub="usr-ana")
    response = api.post(
        URL,
        {"title": "Sin red", "impact": "bajo", "urgency": "alta", "reported_by": "usr-otro"},
        format="json",
    )
    assert response.status_code == 201
    assert response.json()["reported_by"] == "usr-ana"


def test_agente_registra_por_otro_o_por_si_mismo():
    api = client(sub="usr-marta", permisos=AGENTE)
    por_otro = api.post(
        URL,
        {"title": "x", "impact": "bajo", "urgency": "alta", "reported_by": "usr-ana"},
        format="json",
    )
    assert por_otro.json()["reported_by"] == "usr-ana"
    sin_reportante = api.post(
        URL, {"title": "y", "impact": "bajo", "urgency": "alta"}, format="json"
    )
    assert sin_reportante.json()["reported_by"] == "usr-marta"


def test_sin_jwt_reported_by_es_obligatorio(settings):
    settings.JWT_AUTH_ENABLED = False
    response = APIClient().post(
        URL, {"title": "x", "impact": "bajo", "urgency": "alta"}, format="json"
    )
    assert response.status_code == 400
    assert "reported_by" in response.json()["campos"]


def test_actualizar_exige_atender_y_el_historial_usa_el_token():
    incident = nuevo("usr-ana")
    assert (
        client(sub="usr-ana").patch(f"{URL}{incident.pk}/", {"title": "x"}, format="json")
    ).status_code == 403

    response = client(sub="usr-marta", permisos=AGENTE).patch(
        f"{URL}{incident.pk}/",
        {"status": "asignado", "assigned_to": "usr-marta", "changed_by": "suplantado"},
        format="json",
    )
    assert response.status_code == 200
    entry = IncidentHistory.objects.get(incident=incident, field_name="status")
    assert entry.changed_by == "usr-marta"


def test_escalar_exige_permiso_y_usa_el_token():
    incident = nuevo("usr-ana")
    sin_permiso = client(sub="usr-n1", permisos=["tickets:ver", "tickets:atender"])
    assert (
        sin_permiso.post(f"{URL}{incident.pk}/escalate/", {"reason": "x"}, format="json")
    ).status_code == 403
    response = client(sub="usr-marta", permisos=AGENTE).post(
        f"{URL}{incident.pk}/escalate/",
        {"reason": "x", "escalated_by": "suplantado"},
        format="json",
    )
    assert response.status_code == 201
    assert response.json()["escalated_by"] == "usr-marta"


def test_usuario_final_solo_ve_sus_escalamientos():
    propio = nuevo("usr-ana")
    ajeno = nuevo("usr-otro")
    propio.escalate("x", "usr-marta")
    ajeno.escalate("y", "usr-marta")
    results = client(sub="usr-ana").get("/api/incidents/v1/escalations/").json()["results"]
    assert [item["incident"] for item in results] == [propio.pk]


def test_encuesta_solo_la_responde_quien_reporto():
    incident = nuevo("usr-ana")
    Incident.objects.filter(pk=incident.pk).update(status=Status.RESOLVED)
    url = f"{URL}{incident.pk}/survey/"
    agente = client(sub="usr-marta", permisos=AGENTE)
    assert agente.post(url, {"rating": 5}, format="json").status_code == 403
    response = client(sub="usr-ana").post(url, {"rating": 5}, format="json")
    assert response.status_code == 201
    assert response.json()["submitted_by"] == "usr-ana"


def test_health_no_exige_token():
    assert APIClient().get("/health/live").status_code == 200


@override_settings(JWT_AUTH_ENABLED=False)
def test_jwt_desactivado_deja_pasar():
    assert APIClient().get(URL).status_code == 200
