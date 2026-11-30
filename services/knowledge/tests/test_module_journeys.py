"""#267: ciclo HTTP en proceso sobre KB/PostgreSQL; valoración #264 pendiente."""

from uuid import uuid4

import pytest
from django.db import connection
from rest_framework.test import APIClient

from articles.access import ARTICLE_SCOPES
from articles.models import Article, ArticleUsage
from core.permissions import OPERATION_PERMISSIONS
from tests.factories import CategoryFactory

pytestmark = pytest.mark.django_db
BASE = "/api/knowledge/v1/"
ARTICLES = BASE + "articulos/"


def test_unagreed_journey_is_closed(signed_client):
    assert APIClient().post(ARTICLES, {}, format="json").status_code == 401
    assert (
        signed_client({"rol": "administrador"}).post(ARTICLES, {}, format="json").status_code == 403
    )
    assert not Article.objects.exists() and not ArticleUsage.objects.exists()


@pytest.fixture
def journey_policy(article_test_policy, monkeypatch):
    # Asociación SINTÉTICA de ensayo; no se adopta una matriz de permisos real.
    for operation in ("articles.publish", "articles.archive", "articles.usage", "solutions.list"):
        editorial = operation in ("articles.publish", "articles.archive")
        monkeypatch.setitem(
            OPERATION_PERMISSIONS,
            operation,
            frozenset({"tickets:atender" if editorial else "tickets:ver"}),
        )
        monkeypatch.setitem(
            ARTICLE_SCOPES, operation, frozenset({"soporte" if editorial else "empresa"})
        )
    for operation in ("articles.list", "articles.retrieve"):
        monkeypatch.setitem(ARTICLE_SCOPES, operation, frozenset({"empresa"}))


def test_draft_publication_search_usage_retry_and_archive(signed_client, journey_policy, settings):
    assert connection.vendor == "postgresql"
    editor = signed_client({"permisos": ["tickets:ver", "tickets:atender"]})
    reader = signed_client({"permisos": ["tickets:ver"]})
    category = CategoryFactory()
    created = editor.post(ARTICLES, {}, format="json")
    assert created.status_code == 201
    body = created.json()
    detail = f"{ARTICLES}{body['id']}/"
    assert body["estado"] == "borrador" and body["autor_id"] == editor.identity_subject
    assert reader.get(detail).status_code == 404
    assert (
        editor.patch(
            detail,
            {
                "titulo": "Conexiones de impresora",
                "contenido": "Reiniciar la cola de impresión.",
                "categoria": category.pk,
                "visibilidad": "empresa",
            },
            format="json",
        ).status_code
        == 200
    )

    def search_count(expected):
        for path in (ARTICLES, BASE + "soluciones/"):
            response = reader.get(path, {"q": "impresora", "page_size": 1})
            assert response.status_code == 200
            result = response.json()
            assert result["count"] == expected and len(result["results"]) == expected
            if expected:
                assert result["results"][0]["id"] == body["id"]

    search_count(0)
    assert reader.post(detail + "publicar/", {}, format="json").status_code == 403
    assert Article.objects.get(pk=body["id"]).status == "borrador"
    published = editor.post(detail + "publicar/", {}, format="json")
    assert published.status_code == 200 and published.json()["estado"] == "publicado"
    assert editor.post(detail + "publicar/", {}, format="json").json() == published.json()
    assert reader.get(detail).json() == published.json()
    search_count(1)
    assert ArticleUsage.objects.count() == 0  # Consultar/buscar no confirma un uso.
    assert editor.patch(detail, {"titulo": "Edición indebida"}).status_code == 409
    interaction = {"interaccion_id": str(uuid4())}
    usage = reader.post(detail + "usos/", interaction, format="json")
    assert usage.status_code == 201
    retry = reader.post(detail + "usos/", interaction, format="json")
    assert retry.status_code == 200 and retry.json() == usage.json()
    record = ArticleUsage.objects.get()
    assert str(record.article_id) == body["id"]
    assert str(record.actor_id) == reader.identity_subject
    assert record.company == settings.ACCESS_IDENTITY["company"]
    assert record.pk == usage.json()["id"]
    denied = signed_client({"permisos": []})
    assert denied.post(detail + "usos/", interaction, format="json").status_code == 403
    assert ArticleUsage.objects.count() == 1
    archived = editor.post(detail + "archivar/", {}, format="json")
    assert archived.status_code == 200 and archived.json()["estado"] == "archivado"
    assert Article.objects.get(pk=body["id"]).archived_at is not None
    search_count(0)
    assert reader.get(detail).status_code == 404
    assert reader.post(detail + "usos/", interaction, format="json").status_code == 404
    assert ArticleUsage.objects.count() == 1
