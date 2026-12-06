"""Editorial ORM con PostgreSQL, locks observados y datos temporales explícitos."""

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from queue import Queue
from uuid import uuid4

import pytest
from django.core.exceptions import ValidationError
from django.db import OperationalError, close_old_connections, connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIRequestFactory

from articles.editorial import transition_article
from articles.models import Article, Category
from articles.views import ArticleViewSet
from core.errors import Conflict
from tests.conftest import article_url
from tests.factories import ArticleFactory

pytestmark = pytest.mark.django_db(transaction=True)
PUBLISHED, ARCHIVED = Article.Status.PUBLISHED, Article.Status.ARCHIVED


def draft(**changes):
    return ArticleFactory(
        author_id=uuid4(), created_at=timezone.now() - timedelta(days=2), **changes
    )


def snapshot(article):
    return Article.objects.values().get(pk=article.pk)


def worker(function, arguments, started):
    close_old_connections()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SET lock_timeout = '5s'")
            cursor.execute("SELECT pg_backend_pid()")
            started.put(cursor.fetchone()[0])
        return function(*arguments)
    finally:
        connection.close()


def waiting(pool, function, *arguments):
    started = Queue()
    future = pool.submit(worker, function, arguments, started)
    pid = started.get(timeout=5)
    deadline = time.monotonic() + 5
    with connection.cursor() as cursor:
        while time.monotonic() < deadline:
            cursor.execute("SELECT cardinality(pg_blocking_pids(%s)) > 0", [pid])
            if cursor.fetchone()[0]:
                assert not future.done()
                return future
            time.sleep(0.01)  # Sondeo SQL acotado: la prueba exige observar el bloqueo real.
    pytest.fail("No se observó la espera PostgreSQL del trabajador.")


def test_publish_archive_and_retries_preserve_identity_and_fields():
    assert connection.vendor == "postgresql"
    article = draft()
    before = snapshot(article)
    start = timezone.now()
    published = transition_article(article.pk, PUBLISHED)
    after = snapshot(article)
    assert start <= after["published_at"] <= after["updated_at"] <= timezone.now()
    for field in set(before) - {"status", "published_at", "updated_at"}:
        assert before[field] == after[field]
    assert published.status == PUBLISHED
    Category.objects.filter(pk=article.category_id).update(is_active=False)
    with CaptureQueriesContext(connection) as queries:
        transition_article(article.pk, PUBLISHED)
    assert not any(q["sql"].lstrip().upper().startswith("UPDATE") for q in queries)
    assert snapshot(article) == after
    transition_article(article.pk, ARCHIVED)
    final = snapshot(article)
    for field in set(after) - {"status", "archived_at", "updated_at"}:
        assert final[field] == after[field]
    assert final["published_at"] <= final["archived_at"] <= final["updated_at"]
    with CaptureQueriesContext(connection) as queries:
        transition_article(article.pk, ARCHIVED)
    assert not any(q["sql"].lstrip().upper().startswith("UPDATE") for q in queries)
    assert snapshot(article) == final
    with pytest.raises(Conflict) as error:
        transition_article(article.pk, PUBLISHED)
    assert error.value.status_code == 409
    assert error.value.error_code == "transicion_no_permitida"
    assert snapshot(article) == final


def test_archive_incomplete_draft_does_not_fabricate_author():
    article = Article.objects.create(created_at=timezone.now() - timedelta(days=2))
    result = transition_article(article.pk, ARCHIVED)
    assert result.status == ARCHIVED and result.archived_at is not None
    assert result.author_id is None and result.published_at is None
    assert result.title == "" and result.category_id is None


@pytest.mark.parametrize(
    "field,value",
    [
        ("title", " \n\t"),
        ("content", "\t"),
        ("category_id", None),
        ("author_id", None),
    ],
)
def test_invalid_publication_rolls_back(field, value):
    article = draft()
    Article.objects.filter(pk=article.pk).update(**{field: value})
    before = snapshot(article)
    with pytest.raises(ValidationError) as error:
        transition_article(article.pk, PUBLISHED)
    assert ("category" if field == "category_id" else field) in error.value.message_dict
    assert snapshot(article) == before


def test_inactive_category_cannot_publish():
    article = draft()
    Category.objects.filter(pk=article.category_id).update(is_active=False)
    before = snapshot(article)
    with pytest.raises(ValidationError) as error:
        transition_article(article.pk, PUBLISHED)
    assert "category" in error.value.message_dict
    assert snapshot(article) == before


@pytest.mark.parametrize("target", [PUBLISHED, ARCHIVED])
def test_future_creation_is_rejected_without_masking_the_clock(target):
    article = draft()
    future = timezone.now() + timedelta(days=2)
    Article.objects.filter(pk=article.pk).update(created_at=future, updated_at=future)
    before = snapshot(article)
    with pytest.raises(ValidationError) as error:
        transition_article(article.pk, target)
    date_field = "published_at" if target == PUBLISHED else "archived_at"
    assert date_field in error.value.message_dict
    assert snapshot(article) == before


def test_archive_rejects_future_publication_without_changing_data():
    article = draft(status=PUBLISHED)
    future = timezone.now() + timedelta(days=2)
    Article.objects.filter(pk=article.pk).update(published_at=future, updated_at=future)
    before = snapshot(article)
    with pytest.raises(ValidationError) as error:
        transition_article(article.pk, ARCHIVED)
    assert "archived_at" in error.value.message_dict
    assert snapshot(article) == before


def test_missing_article_and_invalid_target_do_not_write():
    with pytest.raises(Article.DoesNotExist):
        transition_article(uuid4(), PUBLISHED)
    article = draft()
    before = snapshot(article)
    with pytest.raises(ValueError):
        transition_article(article.pk, Article.Status.DRAFT)
    assert snapshot(article) == before


@pytest.mark.parametrize("target", [PUBLISHED, ARCHIVED])
def test_write_failure_and_outer_transaction_roll_back(target):
    article = draft()
    before = snapshot(article)

    def fail_after_update(execute, sql, params, many, context):
        result = execute(sql, params, many, context)
        if sql.lstrip().upper().startswith("UPDATE"):
            raise OperationalError("synthetic editorial failure")
        return result

    with connection.execute_wrapper(fail_after_update), pytest.raises(OperationalError):
        transition_article(article.pk, target)
    assert snapshot(article) == before
    with pytest.raises(RuntimeError), transaction.atomic():
        transition_article(article.pk, target)
        raise RuntimeError("synthetic caller failure")
    assert snapshot(article) == before


@pytest.mark.parametrize("target", [PUBLISHED, ARCHIVED])
def test_same_action_serializes_then_retries_without_changing_dates(target):
    article = draft()
    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            Article.objects.select_for_update().get(pk=article.pk)
            pending = waiting(pool, transition_article, article.pk, target)
            first = transition_article(article.pk, target)
        second = pending.result(timeout=10)
    assert second.status == first.status == target
    assert second.updated_at == first.updated_at
    assert snapshot(article)["updated_at"] == first.updated_at


@pytest.mark.parametrize("first,second", [(PUBLISHED, ARCHIVED), (ARCHIVED, PUBLISHED)])
def test_publish_archive_serialize_in_both_orders(first, second):
    article = draft()
    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            Article.objects.select_for_update().get(pk=article.pk)
            pending = waiting(pool, transition_article, article.pk, second)
            transition_article(article.pk, first)
        if first == ARCHIVED:
            with pytest.raises(Conflict):
                pending.result(timeout=10)
        else:
            assert pending.result(timeout=10).status == ARCHIVED
    final = snapshot(article)
    assert final["status"] == ARCHIVED
    assert (final["published_at"] is not None) == (first == PUBLISHED)


def edit_existing_view(identifier, credentials):
    request = APIRequestFactory().patch(
        article_url(identifier), {"contenido": "Confirmado"}, format="json", **credentials
    )
    response = ArticleViewSet.as_view({"patch": "partial_update"})(request, pk=str(identifier))
    return response.status_code


@pytest.mark.parametrize("edit_first", [True, False])
def test_edit_and_publication_use_the_same_article_lock(api, edit_first):
    article = draft(content="Antes")
    credentials = dict(api._credentials)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            Article.objects.select_for_update().get(pk=article.pk)
            if edit_first:
                pending = waiting(pool, transition_article, article.pk, PUBLISHED)
                assert edit_existing_view(article.pk, credentials) == 200
            else:
                pending = waiting(pool, edit_existing_view, article.pk, credentials)
                transition_article(article.pk, PUBLISHED)
        if edit_first:
            assert pending.result(timeout=10).status == PUBLISHED
        else:
            assert pending.result(timeout=10) == 409
    final = snapshot(article)
    assert final["status"] == PUBLISHED
    assert final["content"] == ("Confirmado" if edit_first else "Antes")


def test_publication_rechecks_category_after_waiting():
    article = draft()
    before = snapshot(article)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            category = Category.objects.select_for_update().get(pk=article.category_id)
            pending = waiting(pool, transition_article, article.pk, PUBLISHED)
            category.is_active = False
            category.save(update_fields=["is_active", "updated_at"])
        with pytest.raises(ValidationError):
            pending.result(timeout=10)
    assert snapshot(article) == before


def test_category_lock_lasts_until_the_callers_outer_commit():
    article = draft()
    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            transition_article(article.pk, PUBLISHED)
            pending = waiting(
                pool,
                lambda identifier: Category.objects.filter(pk=identifier).update(is_active=False),
                article.category_id,
            )
        assert pending.result(timeout=10) == 1
    assert snapshot(article)["status"] == PUBLISHED
    assert not Category.objects.get(pk=article.category_id).is_active
