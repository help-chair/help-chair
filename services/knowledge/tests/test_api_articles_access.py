"""Política #255 con JWT RS256 real; sin sustituciones de permisos de producción."""

from uuid import uuid4

import pytest
from rest_framework.test import APIClient

from articles.models import Article
from tests.conftest import ARTICLES_URL, article_url
from tests.factories import ArticleFactory

pytestmark = pytest.mark.django_db
SCOPES = ["tickets:ver", "tickets:atender", "tickets:escalar"]
SENIOR_SCOPES = [*SCOPES, "tickets:resolver"]


@pytest.mark.parametrize("role", ["usuario_final", "agente_n1", "agente_n2", "administrador"])
@pytest.mark.parametrize("permissions", [["tickets:ver"], SCOPES, SENIOR_SCOPES])
def test_capability_visibility_before_count_and_pagination(signed_client, role, permissions):
    actor = str(uuid4())
    client = signed_client({"sub": actor, "rol": role, "permisos": permissions})
    rows = {}
    for state in Article.Status.values:
        for audience in Article.Visibility.values:
            rows[state, audience] = ArticleFactory(status=state, visibility=audience)
    own = ArticleFactory(author_id=actor)
    permitted = {str(rows["publicado", "empresa"].pk)}
    if "tickets:atender" in permissions:
        permitted.add(str(rows["publicado", "soporte"].pk))
        if "tickets:resolver" not in permissions:
            permitted.add(str(own.pk))
        else:
            permitted = {str(row.pk) for row in rows.values()} | {str(own.pk)}
    body = client.get(ARTICLES_URL).json()
    assert body["count"] == len(permitted)
    assert {item["id"] for item in body["results"]} == permitted
    assert client.get(ARTICLES_URL, {"page_size": 1}).json()["count"] == len(permitted)
    for row in [*rows.values(), own]:
        response = client.get(article_url(row.pk))
        assert response.status_code == (200 if str(row.pk) in permitted else 404)


@pytest.mark.parametrize("role", ["usuario_final", "agente_n1", "agente_n2", "administrador"])
@pytest.mark.parametrize(
    "permissions",
    [
        [],
        ["tickets:ver"],
        ["tickets:atender"],
        ["tickets:atender", "tickets:escalar"],
        SENIOR_SCOPES,
    ],
)
def test_operation_role_and_scope_conjunction(signed_client, role, permissions):
    client = signed_client({"rol": role, "permisos": permissions})
    actor = client.identity_subject
    draft = ArticleFactory(author_id=actor)
    published = ArticleFactory(status="publicado", visibility="empresa")
    base = article_url(draft.pk)
    editing = "tickets:atender" in permissions
    editorial = {
        "tickets:atender",
        "tickets:escalar",
        "tickets:resolver",
    } <= set(permissions)
    assert client.get(ARTICLES_URL).status_code == (200 if "tickets:ver" in permissions else 403)
    assert client.post(ARTICLES_URL, {}, format="json").status_code == (201 if editing else 403)
    assert client.patch(base, {"titulo": "Editado"}, format="json").status_code == (
        200 if editing else 403
    )
    assert client.post(base + "publicar/", {}, format="json").status_code == (
        200 if editorial else 403
    )
    assert client.post(base + "archivar/", {}, format="json").status_code == (
        200 if editorial else 403
    )
    assert client.get("/api/knowledge/v1/soluciones/", {"q": "consulta"}).status_code == (
        200 if "tickets:ver" in permissions else 403
    )
    interaction = str(uuid4())
    response = client.post(
        article_url(published.pk) + "usos/", {"interaccion_id": interaction}, format="json"
    )
    assert response.status_code == (201 if "tickets:ver" in permissions else 403)
    response = client.put(
        article_url(published.pk) + f"usos/{interaction}/valoracion/", {"util": True}, format="json"
    )
    assert response.status_code == (201 if "tickets:ver" in permissions else 403)


@pytest.mark.parametrize("role", ["usuario_final", "agente_n1", "agente_n2", "administrador"])
def test_without_resolver_edits_only_own_draft_and_cannot_change_audience(signed_client, role):
    client = signed_client({"rol": role, "permisos": SCOPES})
    own = ArticleFactory(author_id=client.identity_subject)
    foreign = ArticleFactory()
    before = Article.objects.values().get(pk=foreign.pk)
    assert (
        client.patch(article_url(foreign.pk), {"titulo": "Ajeno"}, format="json").status_code == 404
    )
    assert Article.objects.values().get(pk=foreign.pk) == before
    assert client.patch(article_url(own.pk), {"titulo": "Propio"}, format="json").status_code == 200
    assert (
        client.patch(article_url(own.pk), {"visibilidad": "empresa"}, format="json").status_code
        == 403
    )
    assert client.post(ARTICLES_URL, {"visibilidad": "empresa"}, format="json").status_code == 403
    own.refresh_from_db()
    assert own.visibility == "soporte"
    body = client.post(ARTICLES_URL, {}, format="json").json()
    assert body["autor_id"] == client.identity_subject and body["visibilidad"] == "soporte"


@pytest.mark.parametrize("role", ["agente_n2", "administrador"])
def test_senior_edit_draft_only_and_audience_requires_both_scopes(signed_client, role):
    editor = signed_client(
        {"rol": role, "permisos": ["tickets:ver", "tickets:atender", "tickets:resolver"]}
    )
    draft = ArticleFactory()
    before_author = draft.author_id
    assert (
        editor.patch(article_url(draft.pk), {"titulo": "Revisado"}, format="json").status_code
        == 200
    )
    assert (
        editor.patch(article_url(draft.pk), {"visibilidad": "empresa"}, format="json").status_code
        == 403
    )
    senior = signed_client({"rol": role, "permisos": SENIOR_SCOPES})
    assert (
        senior.patch(article_url(draft.pk), {"visibilidad": "empresa"}, format="json").status_code
        == 200
    )
    assert (
        senior.patch(article_url(draft.pk), {"autor_id": str(uuid4())}, format="json").status_code
        == 400
    )
    draft.refresh_from_db()
    assert draft.author_id == before_author
    for state in ("publicado", "archivado"):
        item = ArticleFactory(status=state)
        assert (
            senior.patch(article_url(item.pk), {"titulo": "Rechazado"}, format="json").status_code
            == 409
        )


@pytest.mark.parametrize(
    "changes",
    [
        {"permisos": []},
        {"rol": "administrador", "permisos": ["usuarios:administrar", "empresa:configurar"]},
    ],
)
def test_unrelated_scopes_do_not_authorize(signed_client, changes):
    client = signed_client(changes)
    assert client.get(ARTICLES_URL).status_code == 403
    assert client.post(ARTICLES_URL, {}, format="json").status_code == 403


@pytest.mark.parametrize("changes", [{"empresa": "otra"}, {"token_type": "refresh"}])
def test_identity_rejected_before_permission(signed_client, changes):
    assert signed_client(changes).get(ARTICLES_URL).status_code == 401


def test_admin_session_does_not_authenticate_api(admin_client):
    assert admin_client.post(ARTICLES_URL, {}, content_type="application/json").status_code == 401


def test_author_is_never_taken_from_body(api):
    assert api.post(ARTICLES_URL, {"autor_id": str(uuid4())}, format="json").status_code == 400


def test_health_does_not_validate_bearer(signed_client):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Bearer malformed")
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 200
    assert signed_client.calls == []


@pytest.mark.parametrize("method", ["put", "delete"])
def test_unsupported_methods_authenticate_then_reject(
    signed_client, method, django_assert_num_queries
):
    with django_assert_num_queries(0):
        assert getattr(signed_client(), method)(ARTICLES_URL, {}, format="json").status_code == 405
        assert getattr(APIClient(), method)(ARTICLES_URL, {}, format="json").status_code == 401


def test_unknown_operation_fails_closed(signed_client):
    from rest_framework.test import APIRequestFactory
    from rest_framework.views import APIView

    class Unknown(APIView):
        operation = "unknown"

        def get(self, request):
            raise AssertionError("Unknown operation reached handler")

    client = signed_client()
    response = Unknown.as_view()(APIRequestFactory().get("/unknown", **client._credentials))
    assert response.status_code == 403


@pytest.mark.parametrize("bad", [None, frozenset(), frozenset({"invented"}), {"tickets:ver"}])
def test_malformed_permission_mapping_denies(api, monkeypatch, bad):
    from core.permissions import OPERATION_PERMISSIONS

    monkeypatch.setitem(OPERATION_PERMISSIONS, "articles.list", bad)
    assert api.get(ARTICLES_URL).status_code == 403


@pytest.mark.parametrize("bad", [None, frozenset(), frozenset({"invented"}), {"soporte"}])
def test_malformed_audience_mapping_denies(api, monkeypatch, bad):
    from articles.access import ARTICLE_SCOPES

    monkeypatch.setitem(ARTICLE_SCOPES, "articles.list", bad)
    assert api.get(ARTICLES_URL).status_code == 403


def test_audit_is_committed_only_after_success_without_body(
    api, signed_client, caplog, django_capture_on_commit_callbacks
):
    import logging

    caplog.set_level(logging.INFO, logger="core.audit")
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        response = api.post(ARTICLES_URL, {"titulo": "private body marker"}, format="json")
        assert response.status_code == 201
        assert not caplog.records
    assert len(callbacks) == 1
    messages = [record.getMessage() for record in caplog.records if record.name == "core.audit"]
    assert len(messages) == 1
    assert api.identity_subject in messages[0] and response.json()["id"] in messages[0]
    assert "articles.create" in messages[0] and "private body marker" not in messages[0]
    assert "Bearer" not in messages[0]
    caplog.clear()
    denied = signed_client({"rol": "usuario_final", "permisos": ["tickets:ver"]})
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        assert denied.post(ARTICLES_URL, {}, format="json").status_code == 403
    assert not callbacks and not [
        record for record in caplog.records if record.name == "core.audit"
    ]
