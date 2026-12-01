from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa


@pytest.fixture
def jwt_tokens(settings):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    invalid_private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = (
        private_key.public_key()
        .public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode("ascii")
    )
    settings.SIMPLE_JWT = {
        **settings.SIMPLE_JWT,
        "ALGORITHM": "RS256",
        "VERIFYING_KEY": public_key,
        "JWK_URL": None,
        "ISSUER": "events-test-issuer",
        "USER_ID_CLAIM": "sub",
    }
    settings.EMPRESA_ID = "empresa-test"

    def create_token(
        *,
        subject="user-1",
        role="agente_n1",
        permissions=("tickets:atender",),
        company="empresa-test",
        expires_in=timedelta(minutes=15),
        signing_key=None,
        omit_claims=(),
        extra_claims=None,
    ):
        now = datetime.now(UTC)
        claims = {
            "sub": subject,
            "empresa": company,
            "rol": role,
            "permisos": list(permissions),
            "iat": now,
            "exp": now + expires_in,
            "iss": "events-test-issuer",
            "token_type": "access",
            "jti": str(uuid4()),
            **(extra_claims or {}),
        }
        for claim in omit_claims:
            claims.pop(claim, None)
        key = signing_key or private_key
        pem = key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        return jwt.encode(claims, pem, algorithm="RS256")

    create_token.invalid_private_key = invalid_private_key
    create_token.public_key = public_key
    return create_token


@pytest.fixture
def user_token(jwt_tokens):
    """JWT de un usuario final (sin tickets:atender): Eventos lo reenvía a la KB."""
    return jwt_tokens(subject="end-user-1", role="usuario_final", permissions=())


@pytest.fixture
def fake_kb(settings, monkeypatch):
    """Activa la regla 2 contra la KB simulada de tests/fake_kb.py."""
    from events.services import kb_response
    from tests.fake_kb import FakeKnowledgeBase

    kb = FakeKnowledgeBase()
    settings.USE_REAL_KB = True
    settings.KNOWLEDGE_URL = "http://kb.test"
    settings.KB_TIMEOUT_SECONDS = 2.0
    real_factory = kb_response.get_knowledge_client

    def factory():
        client = real_factory()
        if client is not None:
            client.transport = kb.transport
        return client

    monkeypatch.setattr(kb_response, "get_knowledge_client", factory)
    return kb
