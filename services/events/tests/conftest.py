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

    def create_token(
        *,
        subject="user-1",
        role="agente_n1",
        permissions=("tickets:atender",),
        expires_in=timedelta(minutes=15),
        signing_key=None,
        omit_claims=(),
    ):
        now = datetime.now(UTC)
        claims = {
            "sub": subject,
            "rol": role,
            "permisos": list(permissions),
            "iat": now,
            "exp": now + expires_in,
            "iss": "events-test-issuer",
            "token_type": "access",
            "jti": str(uuid4()),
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
    return create_token
