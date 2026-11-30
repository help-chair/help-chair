"""HTTP/JWT real; positivos solo en snapshot315 y asociaciones de ensayo explícitas."""

import json
import time
from unittest.mock import patch
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from django.db import OperationalError
from rest_framework.test import APIClient

from articles.models import Article
from core import jwks
from tests.factories import ArticleFactory

pytestmark = pytest.mark.django_db
URLS = ["/api/knowledge/v1/articulos/", "/api/knowledge/v1/soluciones/"]


@pytest.fixture
def signed(settings, monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    public.update(kid="search-test", alg="RS256", use="sig")
    config = {"url": "https://access.test/jwks", "issuer": uuid4().hex, "company": uuid4().hex}
    settings.ACCESS_IDENTITY = config
    jwks.key_cache.cache_clear()
    monkeypatch.setattr(jwks, "download_keys", lambda url: {"keys": [public]})

    def client(**changes):
        now = int(time.time())
        claims = dict(
            sub=str(uuid4()),
            empresa=config["company"],
            rol="usuario_final",
            permisos=["tickets:ver"],
            iat=now,
            exp=now + 120,
            iss=config["issuer"],
            token_type="access",
        )
        claims.update(changes)
        api = APIClient()
        api.credentials(
            HTTP_AUTHORIZATION="Bearer "
            + jwt.encode(claims, key, algorithm="RS256", headers={"kid": public["kid"]})
        )
        return api

    yield client
    jwks.key_cache.cache_clear()


@pytest.fixture
def reader(signed, monkeypatch):
    from articles.access import ARTICLE_SCOPES
    from core.permissions import OPERATION_PERMISSIONS

    for operation in ("articles.list", "solutions.list"):
        monkeypatch.setitem(OPERATION_PERMISSIONS, operation, frozenset({"tickets:ver"}))
        monkeypatch.setitem(ARTICLE_SCOPES, operation, frozenset({"empresa"}))
    return signed()


def published(**kwargs):
    return ArticleFactory(status=Article.Status.PUBLISHED, visibility="empresa", **kwargs)


@pytest.mark.parametrize("url", URLS)
@pytest.mark.parametrize("method", ["get", "head", "options"])
def test_closed(signed, url, method):
    assert getattr(APIClient(), method)(url, {"q": "red"}).status_code == 401
    assert getattr(signed(), method)(url, {"q": "red"}).status_code == 403
    assert getattr(signed(empresa="otra"), method)(url, {"q": "red"}).status_code == 401


@pytest.mark.parametrize("url", URLS)
def test_rank_visibility_pages_filters(reader, signed, url, assert_contract_schema):
    first = published(title="Conexiones", content="Guía")
    second = published(title="Guía", content="Conexión")
    ArticleFactory(title="Conexiones")  # borrador no visible
    hidden = published(title="Conexiones", content="Conexiones")
    Article.objects.filter(pk=hidden.pk).update(visibility="soporte")
    archived = ArticleFactory(title="Conexiones", status="archivado")
    response = reader.get(url, {"q": "conexión", "page_size": 1})
    body = response.json()
    assert response.status_code == 200 and body["count"] == 2
    assert body["results"][0]["id"] == str(first.pk)
    assert_contract_schema(body, "PaginaSoluciones" if url == URLS[1] else "PaginaArticulos")
    next_body = reader.get(body["next"]).json()
    assert next_body["results"][0]["id"] == str(second.pk) and next_body["next"] is None
    assert reader.get(url, {"q": "conexión", "categoria": "inexistente"}).json()["count"] == 0
    assert reader.get(url, {"q": "inexistente"}).json()["results"] == []
    assert signed(permisos=[]).get(url, {"q": "conexión"}).status_code == 403
    assert archived.pk != first.pk


@pytest.mark.parametrize(
    "query",
    [
        "q=",
        "q=%20",
        "q=" + "x" * 201,
        "q=x&q=y",
        "q=x&page_size=101",
        "q=x&page=0",
        "q=x&empresa=otra",
        "q=x&categoria=Red",
    ],
)
def test_invalid(reader, query):
    for url in URLS:
        assert reader.get(url + "?" + query).status_code == 400


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        # Válido según el contrato (integer, minimum 1, sin máximo): fuera de rango es 404.
        ("q=x&page=9223372036854775808", 404),
        ("q=x&page=1000000000", 404),
        ("q=x&page=0001", 200),
        ("q=x&page=000", 400),
        ("q=x&page_size=0100", 200),
        ("q=x&page_size=9223372036854775808", 400),
    ],
)
def test_page_numbers_beyond_nine_digits(reader, query, expected):
    published(title="x")
    for url in URLS:
        response = reader.get(url + "?" + query)
        assert response.status_code == expected
        if expected == 404:
            assert response.json()["codigo"] == "no_encontrado"


def test_order_and_solutions_constraints(reader):
    rows = [published(title="Conexiones", content="Guía") for _ in range(3)]
    expected = sorted(str(row.pk) for row in rows)
    body = reader.get(URLS[0], {"q": "conexión"}).json()
    assert [row["id"] for row in body["results"]] == expected
    assert reader.get(URLS[0]).json()["results"][0]["id"] == str(rows[-1].pk)
    assert reader.get(URLS[1]).status_code == 400
    assert reader.get(URLS[1], {"q": "red", "estado": "borrador"}).status_code == 400
    assert reader.get(URLS[0], {"q": "conexión", "estado": "borrador"}).json()["count"] == 0


@pytest.mark.parametrize("url", URLS)
def test_database_error(reader, url):
    with patch(
        "django.db.backends.utils.CursorWrapper.execute", side_effect=OperationalError("privado")
    ):
        response = reader.get(url, {"q": "red"})
    assert response.status_code == 503
    assert response.json()["codigo"] == "servicio_no_disponible"
    assert "privado" not in response.content.decode()


def test_editorial_scope_still_excludes_unpublished_solutions(reader, monkeypatch):
    from articles.access import ARTICLE_SCOPES

    for operation in ("articles.list", "solutions.list"):
        monkeypatch.setitem(ARTICLE_SCOPES, operation, frozenset({"soporte"}))
    draft = ArticleFactory(title="Conexiones")
    item = published(title="Conexiones")
    params = {"q": "conexión", "categoria": item.category_id}
    assert reader.get(URLS[1], params).json()["count"] == 1
    assert reader.get(URLS[0], {"q": "conexión"}).json()["count"] == 2
    assert reader.get(URLS[1], {"q": "conexión"}).json()["results"][0]["id"] == str(item.pk)
    assert draft.status == Article.Status.DRAFT


def test_runtime_schema_envelope():
    from drf_spectacular.generators import SchemaGenerator

    schema = SchemaGenerator().get_schema(request=None, public=True)
    operation = schema["paths"][URLS[1]]["get"]
    ref = operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
    assert set(schema["components"]["schemas"][ref.rsplit("/", 1)[-1]]["properties"]) == {
        "count",
        "next",
        "previous",
        "results",
    }
    assert operation["security"] == [{"bearerAuth": []}]
    page = schema["components"]["schemas"][ref.rsplit("/", 1)[-1]]
    assert (
        page["properties"]["results"]["items"]["$ref"] == "#/components/schemas/ArticuloPublicado"
    )
    params = schema["paths"][URLS[0]]["get"]["parameters"]
    assert {"q", "categoria", "estado", "page", "page_size"} <= {p["name"] for p in params}


@pytest.mark.parametrize(
    "query,status,size",
    [
        ({"page": "0" * 5000 + "1", "page_size": "1"}, 200, 1),
        ({"page": "0" * 5000 + "2", "page_size": "1"}, 200, 1),
        ({"page_size": "0" * 5000 + "1"}, 200, 1),
        ({"page_size": "0" * 5000 + "100"}, 200, 2),
        ({"page": "0" * 5000}, 400, None),
        ({"page_size": "0" * 5000}, 400, None),
        ({"page": "9" * 5000}, 404, None),
        ({"page_size": "9" * 5000}, 400, None),
    ],
    ids=[
        "page-one",
        "page-two",
        "size-one",
        "size-max",
        "zero-page",
        "zero-size",
        "huge-page",
        "huge-size",
    ],
)
def test_pagination_handles_long_decimal_input(reader, query, status, size):
    published(title="Red local primera")
    published(title="Red local segunda")
    for url in URLS:
        response = reader.get(url, {"q": "red", **query})
        assert response.status_code == status
        body = response.json()
        if status == 200:
            assert body["count"] == 2 and len(body["results"]) == size
        else:
            assert body["codigo"] == ("datos_invalidos" if status == 400 else "no_encontrado")
