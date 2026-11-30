"""Regresiones de integración: URLconf real, JWT y PostgreSQL propios de KB."""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from django.apps import apps
from django.db import close_old_connections, connection
from django.test import override_settings
from django.urls import resolve
from django.utils import timezone
from rest_framework.test import APIClient

from articles.models import Article
from core import jwks
from tests.factories import ArticleFactory

pytestmark = pytest.mark.django_db(transaction=True)


def url(row):
    return f"/api/knowledge/v1/articulos/{getattr(row, 'pk', row)}/usos/"


def data():
    return {"interaccion_id": str(uuid4())}


def usages():
    return apps.get_model("articles", "ArticleUsage").objects


@pytest.fixture
def signed(settings, monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    public.update(kid="usage-test", alg="RS256", use="sig")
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

    monkeypatch.setitem(OPERATION_PERMISSIONS, "articles.usage", frozenset({"tickets:ver"}))
    monkeypatch.setitem(ARTICLE_SCOPES, "articles.usage", frozenset({"empresa"}))
    return signed()


def published(**changes):
    return ArticleFactory(status="publicado", visibility="empresa", **changes)


@pytest.mark.parametrize("method", ["post", "get", "options"])
def test_closed(signed, django_assert_num_queries, method):
    with django_assert_num_queries(0):
        assert getattr(APIClient(), method)(url(uuid4()), data(), format="json").status_code == 401
        assert (
            getattr(signed(rol="administrador"), method)(
                url(uuid4()), data(), format="json"
            ).status_code
            == 403
        )
        assert (
            getattr(signed(empresa="otra"), method)(url(uuid4()), data(), format="json").status_code
            == 401
        )


def test_missing_schema_returns_503(reader):
    # El modelo ya está integrado: simular su ausencia sin asumirla como vigente.
    assert apps.get_model("articles", "ArticleUsage") is not None
    target = url(published())
    with patch("articles.usage_api.apps.get_model", side_effect=LookupError):
        result = reader.post(target, data(), format="json")
    assert result.status_code == 503
    assert result.json() == {
        "codigo": "servicio_no_disponible",
        "detalle": "Servicio temporalmente no disponible.",
    }


@override_settings(ROOT_URLCONF="config.urls")
@pytest.mark.parametrize(
    "relative,name,view,method",
    [
        ("articulos/", "article-list", "SearchArticleViewSet", "get"),
        ("articulos/{id}/", "article-detail", "SearchArticleViewSet", "get"),
        ("articulos/{id}/publicar/", "article-publish", "SearchArticleViewSet", "post"),
        ("articulos/{id}/archivar/", "article-archive", "SearchArticleViewSet", "post"),
        ("articulos/{id}/usos/", "article-usage", "UsageView", "post"),
        ("soluciones/", "solutions", "SolutionsView", "get"),
    ],
)
def test_config_urls_preserves_routes_and_closed_access(
    signed, django_assert_num_queries, relative, name, view, method
):
    target = "/api/knowledge/v1/" + relative.format(id=uuid4())
    match = resolve(target, urlconf="config.urls")
    assert match.url_name == name and match.func.cls.__name__ == view
    with django_assert_num_queries(0):
        assert getattr(APIClient(), method)(target, {}, format="json").status_code == 401
        assert (
            getattr(signed(rol="administrador"), method)(target, {}, format="json").status_code
            == 403
        )


def test_retry_identity_and_conflict(reader, signed):
    actor = uuid4()
    reader = signed(sub=str(actor))
    row, other, payload = published(), published(), data()
    before = Article.objects.values().get(pk=row.pk)
    first = reader.post(url(row), payload, format="json")
    assert first.status_code == 201 and first.json()["id"] > 0
    retry = reader.post(url(row), payload, format="json")
    assert retry.status_code == 200 and retry.json() == first.json()
    assert set(first.json()) == {"id", "interaccion_id", "articulo_id", "registrado_en"}
    assert usages().get().actor_id == actor
    assert reader.post(url(other), payload, format="json").status_code == 409
    assert usages().count() == 1 and Article.objects.values().get(pk=row.pk) == before
    assert signed().post(url(other), payload, format="json").status_code == 201
    assert usages().count() == 2  # UUID ajeno no recupera ni revela la fila anterior.


@pytest.mark.parametrize(
    "state,audience,scope,expected",
    [
        ("borrador", "empresa", "soporte", 404),
        ("archivado", "empresa", "soporte", 404),
        ("publicado", "soporte", "empresa", 404),
        ("publicado", "soporte", "soporte", 201),
    ],
)
def test_visibility(reader, monkeypatch, state, audience, scope, expected):
    from articles.access import ARTICLE_SCOPES

    monkeypatch.setitem(ARTICLE_SCOPES, "articles.usage", frozenset({scope}))
    row = ArticleFactory(status=state, visibility=audience)
    assert reader.post(url(row), data(), format="json").status_code == expected
    assert usages().count() == int(expected == 201)


@pytest.mark.parametrize("change", ["archive", "audience", "permission"])
def test_retry_rechecks_access(reader, monkeypatch, change):
    row, payload = published(), data()
    assert reader.post(url(row), payload, format="json").status_code == 201
    before = list(usages().values())
    if change == "permission":
        from core.permissions import OPERATION_PERMISSIONS

        monkeypatch.setitem(OPERATION_PERMISSIONS, "articles.usage", None)
    elif change == "archive":
        Article.objects.filter(pk=row.pk).update(status="archivado", archived_at=timezone.now())
    else:
        Article.objects.filter(pk=row.pk).update(visibility="soporte")
    assert reader.post(url(row), payload, format="json").status_code == (
        403 if change == "permission" else 404
    )
    assert list(usages().values()) == before


@pytest.mark.parametrize(
    "payload",
    [
        None,
        [],
        {},
        {"interaccion_id": 1},
        {"interaccion_id": True},
        {"interaccion_id": "bad"},
        {"interaccion_id": uuid4().hex},
        {**data(), "actor_id": "x"},
        {**data(), "empresa": "x"},
        {**data(), "util": True},
        {**data(), "origen": "events"},
    ],
)
def test_invalid_input(reader, payload):
    assert (
        reader.generic(
            "POST", url(published()), json.dumps(payload), content_type="application/json"
        ).status_code
        == 400
    )
    assert not usages().exists()


def test_invalid_resource_query_and_absent_table(reader):
    assert reader.post(url("bad"), data(), format="json").status_code == 400
    assert reader.post(url(uuid4()), data(), format="json").status_code == 404
    row = published()
    assert reader.post(url(row) + "?empresa=x", data(), format="json").status_code == 400
    with connection.cursor() as cursor:
        cursor.execute("ALTER TABLE articles_articleusage RENAME TO qa_usage_unavailable")
    try:
        result = reader.post(url(row), data(), format="json")
        assert result.status_code == 503 and "qa_usage_unavailable" not in result.content.decode()
    finally:
        with connection.cursor() as cursor:
            cursor.execute("ALTER TABLE qa_usage_unavailable RENAME TO articles_articleusage")
    assert not usages().exists()


def test_rollback_after_insert(reader):
    from articles.usage_api import UsageRead

    with (
        patch.object(UsageRead, "to_representation", side_effect=RuntimeError("synthetic")),
        pytest.raises(RuntimeError),
    ):
        reader.post(url(published()), data(), format="json")
    assert not usages().exists()


@pytest.mark.parametrize("same_article", [True, False])
def test_concurrent_confirmations(reader, same_article):
    first = published()
    rows, payload = [first, first if same_article else published()], data()
    barrier = Barrier(2)

    def worker(row):
        close_old_connections()
        api = APIClient()
        api.credentials(**reader._credentials)

        def execute(run, sql, params, many, context):
            if (same_article and "FOR UPDATE" in sql) or (
                not same_article and sql.startswith('INSERT INTO "articles_articleusage"')
            ):
                barrier.wait(5)
            return run(sql, params, many, context)

        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '5s'")
            with connection.execute_wrapper(execute):
                result = api.post(url(row), payload, format="json")
            return result.status_code, result.json()
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, row) for row in rows]
        results = [pending.result(15) for pending in futures]
    assert sorted(status for status, _ in results) == ([200, 201] if same_article else [201, 409])
    assert usages().count() == 1
    if same_article:
        assert results[0][1] == results[1][1]


def test_runtime_schema():
    from drf_spectacular.generators import SchemaGenerator

    schema = SchemaGenerator().get_schema(request=None, public=True)
    operation = schema["paths"][url("{id}")]["post"]
    assert operation["security"] == [{"bearerAuth": []}]
    assert set(operation["responses"]) == {"200", "201", "400", "401", "403", "404", "409", "503"}
    for status in ("200", "201"):
        ref = operation["responses"][status]["content"]["application/json"]["schema"]["$ref"]
        dto = schema["components"]["schemas"][ref.rsplit("/", 1)[-1]]
        assert set(dto["required"]) == {"id", "interaccion_id", "articulo_id", "registrado_en"}
        assert dto["additionalProperties"] is False
