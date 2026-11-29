"""Requiere #381 canónico; se ejecuta en snapshot privado mientras el PR siga abierto."""

import secrets
import time
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from rest_framework.test import APIClient

from core import jwks
from problems.models import KnownError, Problem, ProblemIncident
from tests.factories import KnownErrorFactory, ProblemFactory, ProblemIncidentFactory


@pytest.fixture
def token(settings, monkeypatch):
    pytest.importorskip(
        "core.identity", reason="#381 aún no integrado; comprobar snapshot canónico"
    )
    settings.ACCESS_IDENTITY = {
        "company": secrets.token_hex(8),
        "issuer": secrets.token_hex(8),
        "url": "https://identity.test/.well-known/jwks.json",
    }
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    public.update(kid="synthetic", alg="RS256", use="sig")
    monkeypatch.setattr(jwks, "download_keys", lambda url: {"keys": [public]})
    jwks.key_cache.cache_clear()

    def sign(**overrides):
        claims = dict(
            sub=str(uuid4()),
            empresa=settings.ACCESS_IDENTITY["company"],
            iss=settings.ACCESS_IDENTITY["issuer"],
            iat=int(time.time()) - 1,
            exp=int(time.time()) + 300,
            rol="administrador",
            permisos=[],
            token_type="access",
        )
        claims.update(overrides)
        return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "synthetic"})

    yield sign
    jwks.key_cache.cache_clear()


@pytest.mark.parametrize("invalid", ["malformed", "expired", "foreign_company", "algorithm"])
def test_invalid_bearer_is_401(token, invalid, caplog):
    value = {
        "malformed": "invalid",
        "expired": token(exp=1),
        "foreign_company": token(empresa=secrets.token_hex(8)),
        "algorithm": jwt.encode({"sub": str(uuid4())}, secrets.token_bytes(48), algorithm="HS256"),
    }[invalid]
    response = APIClient().get("/api/problems/v1/problemas/", HTTP_AUTHORIZATION="Bearer " + value)
    assert response.status_code == 401 and response.json()["codigo"] == "no_autenticado"
    assert value not in caplog.text and value not in str(response.json())
    assert response["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize("outage", [TimeoutError, ValueError])
def test_jwks_outage_is_safe_503_including_retry_window(token, monkeypatch, outage, caplog):
    private = secrets.token_urlsafe(32)

    def fail(url):
        raise outage(private)

    monkeypatch.setattr(jwks, "download_keys", fail)
    for _ in range(2):
        response = APIClient().get(
            "/api/problems/v1/problemas/", HTTP_AUTHORIZATION="Bearer " + token()
        )
        assert (
            response.status_code == 503 and response.json()["codigo"] == "identidad_no_disponible"
        )
        assert private not in str(response.json()) and private not in caplog.text


@pytest.mark.django_db
@pytest.mark.parametrize(
    "permissions",
    [
        [],
        [
            "tickets:ver",
            "tickets:atender",
            "tickets:escalar",
            "empresa:configurar",
            "usuarios:administrar",
        ],
    ],
)
def test_real_endpoints_deny_valid_identity_without_mutating_database(token, permissions):
    problem = ProblemFactory()
    error = KnownErrorFactory(problem=problem)
    link = ProblemIncidentFactory(problem=problem)
    before = tuple(list(model.objects.values()) for model in (Problem, KnownError, ProblemIncident))
    base = "/api/problems/v1/"
    detail = f"{base}problemas/{problem.pk}/"
    known = f"{base}errores-conocidos/{error.pk}/"
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Bearer " + token(permisos=permissions))
    requests = [
        ("get", base + "problemas/"),
        ("post", base + "problemas/"),
        ("get", detail),
        ("patch", detail),
        ("post", detail + "estado/"),
        ("get", detail + "incidentes/"),
        ("post", detail + "incidentes/"),
        ("delete", detail + f"incidentes/{link.incident_id}/"),
        ("get", base + "errores-conocidos/"),
        ("post", base + "errores-conocidos/"),
        ("get", known),
        ("patch", known),
    ]
    for method, path in requests:
        response = getattr(client, method)(path)
        assert response.status_code == 403 and response.json()["codigo"] == "sin_permiso"
    assert (
        tuple(list(model.objects.values()) for model in (Problem, KnownError, ProblemIncident))
        == before
    )
