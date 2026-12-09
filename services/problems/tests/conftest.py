import time
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from rest_framework.test import APIClient

from core import jwks
from core.knowledge import ArticleCheck, ArticleStatus

ROLE_PERMISSIONS = {
    "usuario_final": ["tickets:ver"],
    "agente_n1": ["tickets:ver", "tickets:atender", "tickets:escalar"],
    "agente_n2": ["tickets:ver", "tickets:atender", "tickets:escalar", "tickets:resolver"],
    "administrador": [
        "tickets:ver",
        "tickets:atender",
        "tickets:escalar",
        "tickets:resolver",
        "empresa:configurar",
        "usuarios:administrar",
    ],
}


@pytest.fixture(scope="session")
def private_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def signed_client(settings, monkeypatch, private_key):
    settings.ACCESS_IDENTITY = {
        "company": "test",
        "issuer": "access-test",
        "url": "https://identity.test/.well-known/jwks.json",
    }
    public = jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
    public.update(kid="policy-test", alg="RS256", use="sig")
    monkeypatch.setattr(jwks, "download_keys", lambda url: {"keys": [public]})
    jwks.key_cache.cache_clear()

    def client(role="administrador", subject=None, permissions=None):
        subject = subject or str(uuid4())
        now = int(time.time())
        claims = dict(
            sub=subject,
            empresa="test",
            iss="access-test",
            iat=now - 1,
            exp=now + 300,
            rol=role,
            permisos=ROLE_PERMISSIONS[role] if permissions is None else permissions,
            token_type="access",
        )
        token = jwt.encode(claims, private_key, algorithm="RS256", headers={"kid": "policy-test"})
        result = APIClient()
        result.credentials(HTTP_AUTHORIZATION="Bearer " + token)
        result.identity_subject = subject
        return result

    yield client
    jwks.key_cache.cache_clear()


@pytest.fixture
def api(signed_client):
    """Negocio con JWT firmado y la política real de administrador, sin bypass."""
    return signed_client()


@pytest.fixture(autouse=True)
def no_real_knowledge(monkeypatch):
    """Ninguna prueba llega a una KB real aunque el .env privado defina KB_BASE_URL."""
    monkeypatch.delenv("KB_BASE_URL", raising=False)


class KnowledgeStub:
    """Sustituye la consulta a KB de las vistas: responde ``status`` y registra cada UUID."""

    def __init__(self):
        self.status = ArticleStatus.PUBLISHED
        self.calls = []

    def __call__(self, request, article_id):
        self.calls.append(article_id)
        reason = "timeout" if self.status is ArticleStatus.UNAVAILABLE else ""
        return ArticleCheck(self.status, reason)


@pytest.fixture
def knowledge(monkeypatch):
    stub = KnowledgeStub()
    monkeypatch.setattr("problems.views.check_article_for_request", stub)
    return stub
