"""QA HTTP crítica; positivos solo con la política canónica315 en snapshot privado."""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from django.db import OperationalError, connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from articles.models import Article
from articles.serializers import ArticleReadSerializer
from core import jwks
from tests.factories import ArticleFactory
from tests.test_article_editorial import snapshot, waiting

pytestmark = pytest.mark.django_db(transaction=True)


def url(article, action="publicar"):
    return f"/api/knowledge/v1/articulos/{article.pk}/{action}/"


@pytest.fixture
def signed(settings, monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    public.update(kid="editorial-test", alg="RS256", use="sig")
    config = {"url": "https://access.test/jwks", "issuer": uuid4().hex, "company": uuid4().hex}
    settings.ACCESS_IDENTITY = config
    jwks.key_cache.cache_clear()
    monkeypatch.setattr(jwks, "download_keys", lambda destination: {"keys": [public]})

    def client(**changes):
        now = int(time.time())
        claims = dict(
            sub=str(uuid4()),
            empresa=config["company"],
            rol="agente_n2",
            permisos=["tickets:atender"],
            iat=now,
            exp=now + 120,
            iss=config["issuer"],
            token_type="access",
        )
        claims.update(changes)
        token = jwt.encode(claims, key, algorithm="RS256", headers={"kid": public["kid"]})
        api = APIClient()
        api.credentials(HTTP_AUTHORIZATION="Bearer " + token)
        return api

    yield client
    jwks.key_cache.cache_clear()


@pytest.fixture
def editor(signed, monkeypatch):
    policy = pytest.importorskip("core.permissions", reason="Positivo requiere snapshot315")
    from articles.access import ARTICLE_SCOPES

    for operation in ("articles.publish", "articles.archive"):
        monkeypatch.setitem(policy.OPERATION_PERMISSIONS, operation, frozenset({"tickets:atender"}))
        monkeypatch.setitem(ARTICLE_SCOPES, operation, frozenset({"soporte"}))
    return signed()


def draft():
    return ArticleFactory(author_id=uuid4(), created_at=timezone.now() - timedelta(days=2))


@pytest.mark.parametrize("action", ["publicar", "archivar"])
def test_closed_without_policy_or_identity(signed, action):
    article = draft()
    before = snapshot(article)
    assert APIClient().post(url(article, action), {}, format="json").status_code == 401
    assert signed().post(url(article, action), {}, format="json").status_code == 403
    assert signed(empresa="otra").post(url(article, action), {}, format="json").status_code == 401
    assert snapshot(article) == before


def test_valid_transition_retry_and_identity(editor):
    assert connection.vendor == "postgresql"
    article = draft()
    before = snapshot(article)
    response = editor.post(url(article), {}, format="json")
    assert response.status_code == 200 and response.json()["estado"] == "publicado"
    after = snapshot(article)
    assert after["author_id"] == before["author_id"]
    assert after["created_at"] <= after["published_at"] <= after["updated_at"]
    with CaptureQueriesContext(connection) as queries:
        retry = editor.post(url(article), {}, format="json")
    assert retry.json() == response.json()
    assert not any(q["sql"].lstrip().startswith("UPDATE") for q in queries)
    assert editor.post(url(article, "archivar"), {}, format="json").status_code == 200
    final = snapshot(article)
    assert final["author_id"] == before["author_id"]
    assert final["published_at"] == after["published_at"] <= final["archived_at"]
    assert editor.post(url(article), {}, format="json").status_code == 409
    assert snapshot(article) == final


@pytest.mark.parametrize(
    "data", [None, [], 1, {"estado": "publicado"}, {"autor_id": "x"}, {"id": "x", "empresa": "x"}]
)
def test_body_rejected(editor, data):
    article = draft()
    before = snapshot(article)
    response = editor.post(url(article), json.dumps(data), content_type="application/json")
    assert response.status_code == 400 and snapshot(article) == before


def test_invalid_and_inactive_publication(editor):
    article = draft()
    article.category.is_active = False
    article.category.save()
    before = snapshot(article)
    response = editor.post(url(article), {}, format="json")
    assert response.status_code == 400 and "categoria" in response.json()["campos"]
    assert snapshot(article) == before
    article.category.is_active = True
    article.category.save()
    Article.objects.filter(pk=article.pk).update(author_id=None)
    response = editor.post(url(article), {}, format="json")
    assert response.status_code == 400 and "autor_id" in response.json()["campos"]


def test_reader_missing_and_hidden(editor, monkeypatch):
    from articles.access import ARTICLE_SCOPES

    article = draft()
    for operation in ("articles.publish", "articles.archive"):
        monkeypatch.setitem(ARTICLE_SCOPES, operation, frozenset({"empresa"}))
    assert editor.post(url(article), {}, format="json").status_code == 403
    monkeypatch.setitem(ARTICLE_SCOPES, "articles.publish", frozenset({"soporte"}))
    missing = type("Missing", (), {"pk": uuid4()})()
    assert editor.post(url(missing), {}, format="json").status_code == 404
    # Canonical filter: a denied scope cannot reveal a draft, even if directly queried.
    from articles.access import visible_articles
    from articles.editorial_api import policy_context

    principal, view = policy_context(
        type("Request", (), {"user": editor_user(editor)})(),
        type("View", (), {"action": "archive"})(),
    )
    assert not visible_articles(principal, Article.objects.filter(pk=article.pk)).exists()


def editor_user(editor):
    from rest_framework.test import APIRequestFactory

    from core.identity import AccessAuthentication

    request = APIRequestFactory().get("/", **editor._credentials)
    return AccessAuthentication().authenticate(request)[0]


def test_rollback_after_save_and_database_error(editor):
    article = draft()
    before = snapshot(article)
    with patch.object(
        ArticleReadSerializer, "to_representation", side_effect=OperationalError("synthetic")
    ):
        response = editor.post(url(article), {}, format="json")
    assert response.status_code == 503 and snapshot(article) == before


def test_publish_archive_http_serialize(editor):
    article = draft()

    def archive():
        client = APIClient()
        client.credentials(**editor._credentials)
        return client.post(url(article, "archivar"), {}, format="json").status_code

    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            Article.objects.select_for_update().get(pk=article.pk)
            pending = waiting(pool, archive)
            assert editor.post(url(article), {}, format="json").status_code == 200
        assert pending.result(timeout=10) == 200
    final = snapshot(article)
    assert final["status"] == Article.Status.ARCHIVED
    assert final["published_at"] <= final["archived_at"]
