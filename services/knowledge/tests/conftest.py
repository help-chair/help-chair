import time
from pathlib import Path
from uuid import uuid4

import jwt
import pytest
import yaml
from cryptography.hazmat.primitives.asymmetric import rsa
from openapi_schema_validator import OAS30ReadValidator, oas30_format_checker
from rest_framework.test import APIClient

from core import jwks
from core.permissions import OPERATION_PERMISSIONS

CONTRACT_PATH = Path(__file__).resolve().parents[3] / "contracts/knowledge/openapi.yaml"
ARTICLES_URL = "/api/knowledge/v1/articulos/"


def article_url(pk) -> str:
    return f"{ARTICLES_URL}{pk}/"


@pytest.fixture
def api(signed_client):
    """CRUD positivo con JWT real y la política productiva adoptada."""
    return signed_client(
        {
            "rol": "administrador",
            "permisos": [
                "tickets:ver",
                "tickets:atender",
                "tickets:escalar",
                "tickets:resolver",
                "empresa:configurar",
                "usuarios:administrar",
            ],
        }
    )


@pytest.fixture(scope="session")
def contract():
    return yaml.safe_load(CONTRACT_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def assert_contract_schema(contract):
    """Valida un cuerpo de respuesta contra un esquema de ``components`` del contrato."""

    def check(body, schema_name):
        schema = {
            "$ref": f"#/components/schemas/{schema_name}",
            "components": contract["components"],
        }
        OAS30ReadValidator(schema, format_checker=oas30_format_checker).validate(body)

    return check


@pytest.fixture(scope="session")
def api_private_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def signed_client(settings, monkeypatch, api_private_key):
    config = {
        "url": "https://identity.test/.well-known/jwks.json",
        "issuer": "access-test",
        "company": "test",
    }
    settings.ACCESS_IDENTITY = config
    item = jwt.algorithms.RSAAlgorithm.to_jwk(api_private_key.public_key(), as_dict=True)
    item.update(kid="article-test", alg="RS256", use="sig")
    calls = []

    def download(url):
        calls.append(url)
        return {"keys": [item]}

    monkeypatch.setattr(jwks, "download_keys", download)
    jwks.key_cache.cache_clear()

    def client(changes=None):
        now = int(time.time())
        claims = {
            "sub": str(uuid4()),
            "iat": now - 1,
            "exp": now + 300,
            "iss": config["issuer"],
            "empresa": config["company"],
            "rol": "agente_n1",
            "permisos": ["tickets:ver", "tickets:atender"],
            "token_type": "access",
        }
        claims.update(changes or {})
        token = jwt.encode(
            claims, api_private_key, algorithm="RS256", headers={"kid": "article-test"}
        )
        result = APIClient()
        result.credentials(HTTP_AUTHORIZATION="Bearer " + token)
        result.identity_subject = claims["sub"]
        return result

    client.calls = calls
    yield client
    jwks.key_cache.cache_clear()


@pytest.fixture
def article_test_policy():
    """Comprueba que los ensayos utilizan la matriz productiva, sin sustituirla."""
    assert len(OPERATION_PERMISSIONS) == 10  # Nueve de v1.0.0 + articles.metrics (#266).
    assert all(isinstance(value, frozenset) and value for value in OPERATION_PERMISSIONS.values())
