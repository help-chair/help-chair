"""PostgreSQL/JWT reales; permisos positivos solo mediante asociaciones sintéticas."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import pytest
from django.db import OperationalError, close_old_connections, connection, transaction
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator
from rest_framework.test import APIClient

from articles import feedback_api
from articles.models import Article, ArticleFeedback, ArticleUsage
from tests import test_usage_http as usage_tests

signed = usage_tests.signed
reader = usage_tests.reader
pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def voter(reader, monkeypatch):
    from articles.access import ARTICLE_SCOPES
    from core.permissions import OPERATION_PERMISSIONS

    monkeypatch.setitem(OPERATION_PERMISSIONS, "articles.feedback", frozenset({"tickets:ver"}))
    monkeypatch.setitem(ARTICLE_SCOPES, "articles.feedback", frozenset({"empresa"}))
    return reader


def used(client):
    row, data = usage_tests.published(), usage_tests.data()
    assert client.post(usage_tests.url(row), data, format="json").status_code == 201
    return row, data["interaccion_id"]


def url(row, interaction):
    return f"{usage_tests.url(row)}{interaction}/valoracion/"


def test_create_retry_change(voter):
    row, interaction = used(voter)
    before = (Article.objects.values().get(pk=row.pk), ArticleUsage.objects.values().get())
    first = voter.put(url(row, interaction), {"util": True}, format="json")
    assert first.status_code == 201
    initial = ArticleFeedback.objects.values().get()
    again = voter.put(url(row, interaction), {"util": True}, format="json")
    assert again.status_code == 200 and again.json() == first.json()
    assert ArticleFeedback.objects.values().get() == initial
    changed = voter.put(url(row, interaction), {"util": False}, format="json")
    assert changed.status_code == 200 and changed.json()["util"] is False
    assert changed.json()["creado_en"] == first.json()["creado_en"]
    assert set(first.json()) == {
        "articulo_id",
        "interaccion_id",
        "util",
        "creado_en",
        "actualizado_en",
    }
    assert ArticleFeedback.objects.count() == 1
    assert (Article.objects.values().get(pk=row.pk), ArticleUsage.objects.values().get()) == before


@pytest.mark.parametrize(
    "body",
    [
        None,
        [],
        1,
        True,
        {},
        {"util": None},
        {"util": 0},
        {"util": 1},
        {"util": "true"},
        {"util": "false"},
        {"util": True, "actor_id": "x"},
        {"util": False, "texto": "x"},
    ],
)
def test_strict(voter, body):
    row, interaction = used(voter)
    assert voter.put(url(row, interaction), body, format="json").status_code == 400
    assert not ArticleFeedback.objects.exists()


def test_query_invalid_ids_and_malformed_json(voter):
    row, interaction = used(voter)
    for target in (
        url(row, interaction) + "?empresa=x",
        url(row, "bad"),
        url(row, uuid4().hex),
        url("bad", interaction),
    ):
        assert voter.put(target, {"util": True}, format="json").status_code == 400
    assert voter.put(url(row, interaction), "{", content_type="application/json").status_code == 400
    assert not ArticleFeedback.objects.exists()


@pytest.mark.parametrize("relation", ["actor", "company", "article", "missing"])
def test_ownership(voter, signed, relation):
    row, interaction = used(voter)
    client = voter
    if relation == "actor":
        client = signed()
    elif relation == "company":
        ArticleUsage.objects.update(company="another-synthetic-company")
    elif relation == "article":
        row = usage_tests.published()
    else:
        interaction = str(uuid4())
    assert client.put(url(row, interaction), {"util": True}, format="json").status_code == 404
    assert not ArticleFeedback.objects.exists()


@pytest.mark.parametrize("value", [True, False])
@pytest.mark.parametrize("change", ["archive", "draft", "audience", "permission", "scope"])
def test_revalidate_each_request(voter, monkeypatch, value, change):
    row, interaction = used(voter)
    target = url(row, interaction)
    assert voter.put(target, {"util": True}, format="json").status_code == 201
    before = ArticleFeedback.objects.values().get()
    if change == "archive":
        Article.objects.filter(pk=row.pk).update(status="archivado", archived_at=timezone.now())
    elif change == "draft":
        Article.objects.filter(pk=row.pk).update(status="borrador")
    elif change == "audience":
        Article.objects.filter(pk=row.pk).update(visibility="soporte")
    else:
        from articles.access import ARTICLE_SCOPES
        from core.permissions import OPERATION_PERMISSIONS

        monkeypatch.setitem(
            OPERATION_PERMISSIONS if change == "permission" else ARTICLE_SCOPES,
            "articles.feedback",
            None,
        )
    assert voter.put(target, {"util": value}, format="json").status_code == (
        403 if change in {"permission", "scope"} else 404
    )
    assert ArticleFeedback.objects.values().get() == before


def test_production_denied(signed, django_assert_num_queries):
    from articles.access import ARTICLE_SCOPES
    from core.permissions import OPERATION_PERMISSIONS

    assert OPERATION_PERMISSIONS.get("articles.feedback") is None
    assert ARTICLE_SCOPES.get("articles.feedback") is None
    target = url(uuid4(), uuid4())
    with django_assert_num_queries(0):
        assert APIClient().put(target, {"util": True}, format="json").status_code == 401
        assert (
            signed(rol="administrador").put(target, {"util": True}, format="json").status_code
            == 403
        )
        assert signed(empresa="other").put(target, {"util": True}, format="json").status_code == 401


@pytest.mark.parametrize("existing", [False, True])
def test_rollback(voter, monkeypatch, existing):
    row, interaction = used(voter)
    if existing:
        assert voter.put(url(row, interaction), {"util": True}, format="json").status_code == 201
    before = list(ArticleFeedback.objects.values())

    def fail(*args, **kwargs):
        raise OperationalError("private-synthetic-marker")

    monkeypatch.setattr(feedback_api.FeedbackRead, "to_representation", fail)
    result = voter.put(url(row, interaction), {"util": False}, format="json")
    assert result.status_code == 503 and "private-synthetic-marker" not in str(result.json())
    assert list(ArticleFeedback.objects.values()) == before


def threaded(client, target, value, event):
    close_old_connections()
    try:
        other = APIClient()
        other.credentials(**client._credentials)

        def execute(run, sql, params, many, context):
            if "FOR UPDATE" in sql:
                event.set()
            return run(sql, params, many, context)

        with connection.cursor() as cursor:
            cursor.execute("SET lock_timeout = '5s'")
        with connection.execute_wrapper(execute):
            result = other.put(target, {"util": value}, format="json")
        return result.status_code, result.json()
    finally:
        close_old_connections()


@pytest.mark.parametrize("opposite", [False, True])
def test_concurrent_first_repeat_change(voter, opposite):
    row, interaction = used(voter)
    event = Event()
    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            Article.objects.select_for_update().get(pk=row.pk)
            pending = pool.submit(threaded, voter, url(row, interaction), not opposite, event)
            assert event.wait(5) and not pending.done()
            first = voter.put(url(row, interaction), {"util": True}, format="json")
            assert first.status_code == 201
        status, body = pending.result(10)
    assert status == 200 and body["util"] is not opposite
    assert ArticleFeedback.objects.count() == 1
    if not opposite:
        assert body == first.json()


def test_archive_wins_race(voter):
    row, interaction = used(voter)
    event = Event()
    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            Article.objects.select_for_update().get(pk=row.pk)
            pending = pool.submit(threaded, voter, url(row, interaction), True, event)
            assert event.wait(5) and not pending.done()
            Article.objects.filter(pk=row.pk).update(status="archivado", archived_at=timezone.now())
        assert pending.result(10)[0] == 404
    assert not ArticleFeedback.objects.exists()


def test_runtime_schema():
    schema = SchemaGenerator().get_schema(request=None, public=True)
    operation = schema["paths"][
        "/api/knowledge/v1/articulos/{id}/usos/{interaccion_id}/valoracion/"
    ]["put"]
    assert operation["operationId"] == "registrarValoracionArticulo"
    assert operation["security"] == [{"bearerAuth": []}]
    assert set(operation["responses"]) == {"200", "201", "400", "401", "403", "404", "503"}
    dto = schema["components"]["schemas"]["ValoracionEscribir"]
    assert dto["additionalProperties"] is False and dto["required"] == ["util"]
    assert dto["properties"]["util"]["type"] == "boolean"
