"""Acceso real: JWT firmado, permiso de operación y audiencia explícitos de ensayo."""

import uuid
from types import SimpleNamespace

import pytest
from rest_framework.test import APIClient

from articles.access import ARTICLE_SCOPES, ArticlePermission
from articles.models import Article
from core.identity import Identity
from core.permissions import OPERATION_PERMISSIONS
from tests.conftest import ARTICLES_URL, article_url
from tests.factories import ArticleFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def end_user_audience(article_test_policy, monkeypatch):
    for operation in ("articles.list", "articles.retrieve", "articles.update"):
        monkeypatch.setitem(ARTICLE_SCOPES, operation, frozenset({"empresa"}))


def test_explicit_support_policy_sees_every_state_and_audience(api):
    for status in Article.Status.values:
        for visibility in Article.Visibility.values:
            ArticleFactory(status=status, visibility=visibility)
    assert api.get(ARTICLES_URL).json()["count"] == 6


def test_admin_session_does_not_authenticate_the_api(admin_client):
    response = admin_client.post(ARTICLES_URL, {}, content_type="application/json")
    assert response.status_code == 401 and not Article.objects.exists()


def test_filters_cannot_widen_the_audience(api, end_user_audience):
    visible = ArticleFactory(status="publicado", visibility="empresa")
    ArticleFactory(status="publicado", visibility="soporte")
    ArticleFactory(status="borrador", visibility="empresa")
    assert [item["id"] for item in api.get(ARTICLES_URL).json()["results"]] == [str(visible.pk)]
    assert api.get(ARTICLES_URL, {"estado": "borrador"}).json()["count"] == 0
    assert api.get(ARTICLES_URL, {"page_size": 1}).json()["count"] == 1
    assert api.get(ARTICLES_URL, {"page": 2}).status_code == 404


def test_an_article_outside_the_audience_is_404(api, end_user_audience):
    hidden = ArticleFactory(status="borrador", visibility="soporte")
    assert api.get(article_url(hidden.pk)).status_code == 404
    response = api.patch(article_url(hidden.pk), {"titulo": "x"}, format="json")
    # La audiencia empresa no autoriza operaciones editoriales.
    assert response.status_code == 403
    hidden.refresh_from_db()
    assert hidden.title != "x"


def test_author_comes_from_the_principal_not_from_the_body(api):
    response = api.post(ARTICLES_URL, {"titulo": "Con autor"}, format="json")
    assert response.status_code == 201
    assert response.json()["autor_id"] == api.identity_subject
    forged = str(uuid.uuid4())
    assert api.post(ARTICLES_URL, {"autor_id": forged}, format="json").status_code == 400


@pytest.mark.parametrize(
    ("method", "url"),
    [
        ("get", ARTICLES_URL),
        ("post", ARTICLES_URL),
        ("get", "detail"),
        ("patch", "detail"),
    ],
)
def test_production_matrix_denies_even_a_valid_identity(
    signed_client,
    method,
    url,
    assert_contract_schema,
):
    article = ArticleFactory()
    before = Article.objects.values().get(pk=article.pk)
    target = article_url(article.pk) if url == "detail" else url
    response = getattr(signed_client(), method)(target, {"titulo": "x"}, format="json")
    assert response.status_code == 403 and response.json()["codigo"] == "no_permitido"
    assert_contract_schema(response.json(), "Error")
    assert Article.objects.count() == 1
    assert Article.objects.values().get(pk=article.pk) == before


@pytest.mark.parametrize("header", [None, "Basic abc", "Bearer malformed"])
def test_missing_or_invalid_identity_is_401(header, article_test_policy):
    client = APIClient()
    if header:
        client.credentials(HTTP_AUTHORIZATION=header)
    response = client.get(ARTICLES_URL)
    assert response.status_code == 401 and response["WWW-Authenticate"] == "Bearer"
    assert response.json()["codigo"] == "no_autenticado"


@pytest.mark.parametrize(
    "changes",
    [
        {"permisos": []},
        {"permisos": ["usuarios:administrar"], "rol": "administrador"},
    ],
)
def test_role_and_unrelated_permissions_never_grant_access(
    signed_client, article_test_policy, changes
):
    assert signed_client(changes).get(ARTICLES_URL).status_code == 403


@pytest.mark.parametrize("changes", [{"empresa": "foreign"}, {"token_type": "refresh"}])
def test_stack_and_token_type_checked_before_permission(
    signed_client, article_test_policy, changes
):
    assert signed_client(changes).get(ARTICLES_URL).status_code == 401


@pytest.mark.parametrize("bad", [None, frozenset(), frozenset({"invented"}), {"tickets:ver"}])
def test_invalid_permission_mapping_denies(api, monkeypatch, bad):
    monkeypatch.setitem(OPERATION_PERMISSIONS, "articles.list", bad)
    assert api.get(ARTICLES_URL).status_code == 403


@pytest.mark.parametrize("bad", [None, frozenset(), frozenset({"invented"}), {"soporte"}])
def test_invalid_scope_mapping_denies(api, monkeypatch, bad):
    monkeypatch.setitem(ARTICLE_SCOPES, "articles.list", bad)
    assert api.get(ARTICLES_URL).status_code == 403


def test_company_scope_never_allows_create_or_update(api, monkeypatch):
    article = ArticleFactory()
    for operation in ("articles.create", "articles.update"):
        monkeypatch.setitem(ARTICLE_SCOPES, operation, frozenset({"empresa"}))
    assert api.post(ARTICLES_URL, {}, format="json").status_code == 403
    assert api.patch(article_url(article.pk), {"titulo": "x"}, format="json").status_code == 403


@pytest.mark.parametrize("operation", ["unknown", None, ["articles.list"]])
def test_unknown_operation_is_denied(article_test_policy, operation):
    request = SimpleNamespace(
        user=Identity(str(uuid.uuid4()), "test", "agente_n1", frozenset({"tickets:ver"}))
    )
    view = SimpleNamespace(operation=operation)
    assert not ArticlePermission().has_permission(request, view)
    assert not ArticlePermission().has_permission(request, SimpleNamespace())


def test_health_ignores_invalid_bearer_without_downloading_keys(signed_client):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Bearer malformed")
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 200
    assert signed_client.calls == []


@pytest.mark.parametrize("method", ["put", "delete"])
@pytest.mark.parametrize("credential", ["valid", "missing", "invalid"])
def test_unsupported_methods_authenticate_then_reject_without_business_queries(
    signed_client,
    method,
    credential,
    django_assert_num_queries,
):
    client = signed_client() if credential == "valid" else APIClient()
    if credential == "invalid":
        client.credentials(HTTP_AUTHORIZATION="Bearer malformed")
    with django_assert_num_queries(0):
        response = getattr(client, method)(ARTICLES_URL, {}, format="json")
    assert response.status_code == (405 if credential == "valid" else 401)
    assert not Article.objects.exists()


def test_read_permission_never_allows_editorial_writes(signed_client, article_test_policy):
    client = signed_client({"permisos": ["tickets:ver"]})
    article = ArticleFactory()
    assert client.get(ARTICLES_URL).status_code == 200
    assert client.post(ARTICLES_URL, {}, format="json").status_code == 403
    assert client.patch(article_url(article.pk), {"titulo": "x"}, format="json").status_code == 403


def test_options_metadata_has_no_domain_permission(signed_client):
    assert signed_client().options(ARTICLES_URL).status_code == 403


def test_unknown_get_action_is_403_through_real_drf_authentication(
    signed_client, article_test_policy
):
    from rest_framework.test import APIRequestFactory
    from rest_framework.views import APIView

    class Unknown(APIView):
        operation = "unknown"

        def get(self, request):
            raise AssertionError("Unknown operation reached business handler")

    client = signed_client()
    request = APIRequestFactory().get("/unknown", **client._credentials)
    response = Unknown.as_view()(request)
    assert response.status_code == 403
    assert response.data["codigo"] == "no_permitido"
