"""JWT de Accesos en Eventos: firma, vencimiento, tokens manipulados, algoritmo, empresa,
permisos de configuración por rol y actor del historial (la cabecera X-Actor-Ref se ignora)."""

import base64
import hashlib
import hmac
import json
import runpy
from datetime import timedelta
from pathlib import Path

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.conf import settings as django_settings
from django.core.exceptions import ImproperlyConfigured
from rest_framework.request import Request
from rest_framework.test import APIClient, APIRequestFactory

from events.actors import get_actor_ref
from events.authentication import AccessTokenUser, EventsJWTAuthentication
from events.models import BusinessService, EventHistory

pytestmark = pytest.mark.django_db

SETTINGS_FILE = Path(__file__).resolve().parents[1] / "config" / "settings.py"
ADMIN = {
    "role": "administrador",
    "permissions": ("tickets:ver", "tickets:atender", "empresa:configurar"),
}
AGENT = {"role": "agente_n1", "permissions": ("tickets:ver", "tickets:atender")}
END_USER = {"role": "usuario_final", "permissions": ("tickets:ver",)}
FORBIDDEN_DETAIL = "Se requiere el permiso empresa:configurar."


def _client(token=None):
    client = APIClient()
    if token is not None:
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _claims(token):
    payload = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


def _tampered(token, **changes):
    header, _, signature = token.split(".")
    payload = _b64(json.dumps({**_claims(token), **changes}).encode())
    return f"{header}.{payload}.{signature}"


def _unsigned(token):
    header = _b64(json.dumps({"alg": "none", "typ": "JWT"}).encode())
    return f"{header}.{token.split('.')[1]}."


def _hmac_signed_with_public_key(token, public_key):
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    signing_input = f"{header}.{token.split('.')[1]}"
    signature = hmac.new(public_key.encode(), signing_input.encode(), hashlib.sha256).digest()
    return f"{signing_input}.{_b64(signature)}"


def _public_pem(private_key):
    return (
        private_key.public_key()
        .public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode("ascii")
    )


INVALID_TOKENS = {
    "no es un JWT": lambda tokens: "no-es-un-jwt",
    "vencido": lambda tokens: tokens(expires_in=timedelta(seconds=-1), **AGENT),
    "firmado con otra llave": lambda tokens: tokens(
        signing_key=tokens.invalid_private_key, **ADMIN
    ),
    "rol manipulado": lambda tokens: _tampered(
        tokens(**AGENT), rol="administrador", permisos=["empresa:configurar"]
    ),
    "vencimiento manipulado": lambda tokens: _tampered(
        tokens(expires_in=timedelta(seconds=-1), **AGENT), exp=4102444800
    ),
    "sub manipulado": lambda tokens: _tampered(tokens(**AGENT), sub="otro-usuario"),
    "sin firma (alg none)": lambda tokens: _unsigned(tokens(**ADMIN)),
    "HS256 con la clave pública": lambda tokens: _hmac_signed_with_public_key(
        tokens(**ADMIN), tokens.public_key
    ),
    "otro emisor": lambda tokens: tokens(extra_claims={"iss": "otro-emisor"}, **AGENT),
    "token de refresco": lambda tokens: tokens(extra_claims={"token_type": "refresh"}, **AGENT),
    "sin empresa": lambda tokens: tokens(omit_claims=("empresa",), **AGENT),
    "otra empresa": lambda tokens: tokens(company="otra-empresa", **ADMIN),
    "sin rol": lambda tokens: tokens(omit_claims=("rol",), **AGENT),
    "permisos no son lista": lambda tokens: tokens(
        extra_claims={"permisos": "empresa:configurar"}, role="administrador"
    ),
    "sub demasiado largo": lambda tokens: tokens(subject="u" * 65, **AGENT),
}


def _write_requests(service_id):
    return [
        ("post", "/api/v1/services", {"code": "nuevo", "name": "Nuevo", "importance": "LOW"}),
        ("patch", f"/api/v1/services/{service_id}", {"name": "Pagos v2"}),
        (
            "put",
            f"/api/v1/services/{service_id}",
            {"name": "Pagos v3", "importance": "LOW", "is_active": True},
        ),
        ("put", "/api/v1/priority-matrix/LOW/LOW", {"priority": "P2"}),
        ("delete", f"/api/v1/services/{service_id}", None),
    ]


@pytest.fixture
def service():
    return BusinessService.objects.create(code="pagos", name="Pagos", importance="HIGH")


def test_a_valid_token_exposes_subject_role_company_and_permissions(jwt_tokens):
    token = jwt_tokens(subject="admin-1", **ADMIN)
    request = APIRequestFactory().get("/api/v1/services", HTTP_AUTHORIZATION=f"Bearer {token}")

    user, claims = EventsJWTAuthentication().authenticate(request)

    assert isinstance(user, AccessTokenUser)
    assert user.is_authenticated
    assert (user.id, user.role, user.company) == ("admin-1", "administrador", "empresa-test")
    assert user.permissions == {"tickets:ver", "tickets:atender", "empresa:configurar"}
    assert claims["sub"] == "admin-1"


def test_get_actor_ref_returns_the_token_subject_and_ignores_the_actor_header(jwt_tokens):
    factory = APIRequestFactory()
    token = jwt_tokens(subject="agent-9", **AGENT)
    authenticated = Request(
        factory.get("/", HTTP_AUTHORIZATION=f"Bearer {token}", HTTP_X_ACTOR_REF="intruso"),
        authenticators=[EventsJWTAuthentication()],
    )
    anonymous = Request(factory.get("/", HTTP_X_ACTOR_REF="intruso"), authenticators=[])

    assert get_actor_ref(authenticated) == "agent-9"
    assert get_actor_ref(anonymous) == ""


def test_the_actor_header_is_ignored_when_writing_configuration(jwt_tokens):
    admin = _client(jwt_tokens(subject="admin-1", **ADMIN))
    response = admin.post(
        "/api/v1/services",
        {"code": "nuevo", "name": "Nuevo", "importance": "LOW"},
        format="json",
        HTTP_X_ACTOR_REF="intruso",
    )

    assert response.status_code == 201
    created = BusinessService.objects.get(pk=response.json()["id"])
    assert (created.created_by_ref, created.updated_by_ref) == ("admin-1", "admin-1")


def test_anonymous_events_never_take_the_actor_from_the_header():
    response = _client().post(
        "/api/v1/events",
        {"origin": "USER", "title": "Sin sesión", "message": "Reporte"},
        format="json",
        HTTP_X_ACTOR_REF="intruso",
    )

    assert response.status_code == 201
    actors = EventHistory.objects.filter(event_id=response.json()["id"]).values_list(
        "actor_ref", flat=True
    )
    assert actors
    assert "intruso" not in set(actors)


def test_the_actor_header_switch_no_longer_exists():
    assert not hasattr(django_settings, "ALLOW_ACTOR_HEADER")


@pytest.mark.parametrize(
    "path", ["/api/v1/services", "/api/v1/services/1", "/api/v1/priority-matrix"]
)
def test_configuration_reads_without_token_get_401_with_the_error_format(path):
    response = _client().get(path)

    assert response.status_code == 401
    assert response.json()["code"] == "not_authenticated"
    assert set(response.json()) == {"code", "detail"}


@pytest.mark.parametrize("build", INVALID_TOKENS.values(), ids=INVALID_TOKENS.keys())
def test_invalid_tokens_get_401_with_the_error_format(jwt_tokens, build):
    response = _client(build(jwt_tokens)).get("/api/v1/services")

    assert response.status_code == 401
    assert response.json()["code"] == "token_not_valid"
    assert set(response.json()) == {"code", "detail"}


def test_a_tampered_role_cannot_write_configuration(jwt_tokens):
    escalated = _tampered(jwt_tokens(**AGENT), rol="administrador", permisos=["empresa:configurar"])
    response = _client(escalated).post(
        "/api/v1/services",
        {"code": "nuevo", "name": "Nuevo", "importance": "LOW"},
        format="json",
    )

    assert response.status_code == 401
    assert not BusinessService.objects.filter(code="nuevo").exists()


@pytest.mark.parametrize(
    "profile", [ADMIN, AGENT, END_USER], ids=["administrador", "agente_n1", "usuario_final"]
)
def test_any_authenticated_role_reads_the_configuration(jwt_tokens, service, profile):
    api = _client(jwt_tokens(**profile))

    for path in ("/api/v1/services", f"/api/v1/services/{service.pk}", "/api/v1/priority-matrix"):
        assert api.get(path).status_code == 200, path


def test_configuration_writes_without_token_get_401(service):
    api = _client()

    for method, path, body in _write_requests(service.pk):
        response = getattr(api, method)(path, body, format="json")
        assert response.status_code == 401, (method, path)
        assert response.json()["code"] == "not_authenticated"


FORBIDDEN_PROFILES = {
    "agente_n1": AGENT,
    "usuario_final": END_USER,
    "administrador sin empresa:configurar": {
        "role": "administrador",
        "permissions": ("tickets:ver",),
    },
}


@pytest.mark.parametrize("profile", FORBIDDEN_PROFILES.values(), ids=FORBIDDEN_PROFILES.keys())
def test_configuration_writes_without_the_admin_permission_get_403(jwt_tokens, service, profile):
    api = _client(jwt_tokens(**profile))

    for method, path, body in _write_requests(service.pk):
        response = getattr(api, method)(path, body, format="json")
        assert response.status_code == 403, (method, path)
        assert response.json() == {"code": "permission_denied", "detail": FORBIDDEN_DETAIL}
    assert BusinessService.objects.filter(pk=service.pk, name="Pagos").exists()


def test_the_admin_permission_allows_every_configuration_write(jwt_tokens, service):
    api = _client(jwt_tokens(subject="admin-1", **ADMIN))

    statuses = [
        getattr(api, method)(path, body, format="json").status_code
        for method, path, body in _write_requests(service.pk)
    ]

    assert statuses == [201, 200, 200, 200, 204]


def test_without_empresa_id_any_company_is_accepted(settings, jwt_tokens):
    settings.EMPRESA_ID = ""

    response = _client(jwt_tokens(company="otra-empresa", **AGENT)).get("/api/v1/services")

    assert response.status_code == 200


def test_the_algorithm_is_taken_from_the_settings(settings, jwt_tokens):
    rs256_token = jwt_tokens(**AGENT)
    ec_key = ec.generate_private_key(ec.SECP256R1())
    settings.SIMPLE_JWT = {
        **settings.SIMPLE_JWT,
        "ALGORITHM": "ES256",
        "VERIFYING_KEY": _public_pem(ec_key),
    }
    es256_token = jwt.encode(_claims(rs256_token), ec_key, algorithm="ES256")

    assert _client(es256_token).get("/api/v1/services").status_code == 200
    assert _client(rs256_token).get("/api/v1/services").status_code == 401


def test_settings_read_the_algorithm_and_the_company_from_the_environment(monkeypatch):
    monkeypatch.delenv("JWT_ALGORITHM", raising=False)
    monkeypatch.delenv("EMPRESA_ID", raising=False)
    defaults = runpy.run_path(str(SETTINGS_FILE))

    monkeypatch.setenv("JWT_ALGORITHM", "es256")
    monkeypatch.setenv("EMPRESA_ID", " empresa-demo ")
    configured = runpy.run_path(str(SETTINGS_FILE))

    assert (defaults["SIMPLE_JWT"]["ALGORITHM"], defaults["EMPRESA_ID"]) == ("RS256", "")
    assert (configured["SIMPLE_JWT"]["ALGORITHM"], configured["EMPRESA_ID"]) == (
        "ES256",
        "empresa-demo",
    )
    assert "ALLOW_ACTOR_HEADER" not in configured


@pytest.mark.parametrize("algorithm", ["HS256", "HS512", "none", "inventado"])
def test_settings_reject_algorithms_that_are_not_asymmetric(monkeypatch, algorithm):
    monkeypatch.setenv("JWT_ALGORITHM", algorithm)

    with pytest.raises(ImproperlyConfigured, match="JWT_ALGORITHM"):
        runpy.run_path(str(SETTINGS_FILE))
