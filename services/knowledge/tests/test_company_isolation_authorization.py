"""#268 — aislamiento entre empresas y matriz #255 en Knowledge, con JWT RS256 real.

Complementa test_api_articles_access, test_search_http, test_usage_http,
test_feedback_http y test_editorial_http; los casos ya cubiertos allí no se repiten
(ver docs/reports/problems-knowledge-aislamiento.md).
"""

from types import SimpleNamespace
from uuid import uuid4

import pytest

from articles.models import Article, ArticleFeedback, ArticleUsage
from tests.conftest import ARTICLES_URL, article_url
from tests.factories import ArticleFactory

pytestmark = pytest.mark.django_db
SCOPES = ["tickets:ver", "tickets:atender", "tickets:escalar"]
STACK = "test"  # Empresa del stack en la fixture signed_client.
FOREIGN = {"empresa": "otra-empresa", "rol": "administrador", "permisos": SCOPES}
SOLUTIONS_URL = "/api/knowledge/v1/soluciones/"
ROUTES = [
    "lista",
    "detalle",
    "crear",
    "editar",
    "publicar",
    "archivar",
    "busqueda",
    "soluciones",
    "usos",
    "valoracion",
]
ID_ROUTES = ["detalle", "editar", "publicar", "archivar", "usos", "valoracion"]
BODY_ROUTES = ["crear", "editar", "publicar", "archivar", "usos", "valoracion"]


def route(name, article_id, interaction_id):
    detail = article_url(article_id)
    return {
        "lista": ("get", ARTICLES_URL, None),
        "detalle": ("get", detail, None),
        "crear": ("post", ARTICLES_URL, {"titulo": "Intento ajeno"}),
        "editar": ("patch", detail, {"titulo": "Intento ajeno"}),
        "publicar": ("post", f"{detail}publicar/", {}),
        "archivar": ("post", f"{detail}archivar/", {}),
        "busqueda": ("get", f"{ARTICLES_URL}?q=conexiones", None),
        "soluciones": ("get", f"{SOLUTIONS_URL}?q=conexiones", None),
        "usos": ("post", f"{detail}usos/", {"interaccion_id": interaction_id}),
        "valoracion": ("put", f"{detail}usos/{interaction_id}/valoracion/", {"util": False}),
    }[name]


def call(client, method, path, body, **headers):
    if body is None:
        return getattr(client, method)(path, **headers)
    return getattr(client, method)(path, body, format="json", **headers)


def with_query(path, extra):
    return f"{path}{'&' if '?' in path else '?'}{extra}"


def snapshot():
    return (
        list(Article.objects.order_by("pk").values()),
        list(ArticleUsage.objects.order_by("pk").values()),
        list(ArticleFeedback.objects.order_by("pk").values()),
    )


def assert_unauthenticated(response):
    assert response.status_code == 401
    assert response["WWW-Authenticate"] == "Bearer"
    assert response.json()["codigo"] == "no_autenticado"


@pytest.fixture
def stack(signed_client):
    """Datos del stack: borrador, publicado empresa y un uso valorado por su actor."""
    reader = signed_client({"rol": "usuario_final", "permisos": ["tickets:ver"]})
    published = ArticleFactory(status="publicado", visibility="empresa", title="Conexiones")
    draft = ArticleFactory(title="Conexiones en borrador")
    interaction = str(uuid4())
    usage = article_url(published.pk) + "usos/"
    assert reader.post(usage, {"interaccion_id": interaction}, format="json").status_code == 201
    vote = f"{usage}{interaction}/valoracion/"
    assert reader.put(vote, {"util": True}, format="json").status_code == 201
    return SimpleNamespace(published=published, draft=draft, interaction=interaction)


# --- A) Aislamiento entre empresas ---------------------------------------------------------------


@pytest.mark.parametrize("name", ROUTES)
def test_foreign_company_is_401_on_every_business_route_without_mutation(
    signed_client, stack, name
):
    foreign = signed_client(FOREIGN)
    target = stack.draft if name == "publicar" else stack.published
    before = snapshot()
    assert_unauthenticated(call(foreign, *route(name, target.pk, stack.interaction)))
    assert snapshot() == before


@pytest.mark.parametrize("name", ID_ROUTES)
def test_foreign_company_response_does_not_reveal_existence(signed_client, stack, name):
    foreign = signed_client(FOREIGN)
    existing = call(foreign, *route(name, stack.published.pk, stack.interaction))
    missing = call(foreign, *route(name, uuid4(), uuid4()))
    assert_unauthenticated(existing)
    assert (missing.status_code, missing.json(), missing["WWW-Authenticate"]) == (
        existing.status_code,
        existing.json(),
        existing["WWW-Authenticate"],
    )


@pytest.mark.parametrize("name", ROUTES)
@pytest.mark.parametrize(
    "vector", ["query", "header_x_empresa", "header_x_company", "header_empresa"]
)
def test_query_or_header_cannot_select_the_stack_company(signed_client, stack, name, vector):
    foreign = signed_client(FOREIGN)
    method, path, body = route(name, stack.published.pk, stack.interaction)
    headers = {}
    if vector == "query":
        path = with_query(path, f"empresa={STACK}")
    else:
        headers[
            {"header_x_empresa": "HTTP_X_EMPRESA", "header_x_company": "HTTP_X_COMPANY"}.get(
                vector, "HTTP_EMPRESA"
            )
        ] = STACK
    before = snapshot()
    assert_unauthenticated(call(foreign, method, path, body, **headers))
    assert snapshot() == before


@pytest.mark.parametrize("name", BODY_ROUTES)
def test_body_cannot_select_the_stack_company(signed_client, stack, name):
    foreign = signed_client(FOREIGN)
    method, path, body = route(name, stack.published.pk, stack.interaction)
    before = snapshot()
    assert_unauthenticated(call(foreign, method, path, {**body, "empresa": STACK}))
    assert snapshot() == before


def test_stack_identity_keeps_its_company_despite_client_hints(signed_client):
    reader = signed_client({"rol": "usuario_final", "permisos": ["tickets:ver"]})
    article = ArticleFactory(status="publicado", visibility="empresa")
    usage = article_url(article.pk) + "usos/"
    response = reader.post(
        usage,
        {"interaccion_id": str(uuid4())},
        format="json",
        HTTP_X_EMPRESA="otra-empresa",
        HTTP_X_COMPANY="otra-empresa",
        HTTP_EMPRESA="otra-empresa",
    )
    assert response.status_code == 201
    assert list(ArticleUsage.objects.values_list("company", flat=True)) == [STACK]
    editor = signed_client({"rol": "administrador", "permisos": SCOPES})
    before = snapshot()
    rejected = editor.post(ARTICLES_URL, {"titulo": "T", "empresa": "otra-empresa"}, format="json")
    assert rejected.status_code == 400
    assert snapshot() == before


# --- B) Matriz de autorización -------------------------------------------------------------------


@pytest.fixture
def every_state_and_audience():
    rows = {}
    for state in Article.Status.values:
        for audience in Article.Visibility.values:
            rows[state, audience] = ArticleFactory(
                status=state, visibility=audience, title="Conexiones", content="Conexiones"
            )
    return rows


@pytest.mark.parametrize("url", [ARTICLES_URL, SOLUTIONS_URL])
@pytest.mark.parametrize(
    ("role", "permissions"),
    [
        ("usuario_final", ["tickets:ver"]),
        ("usuario_final", ["tickets:ver", "usuarios:administrar"]),
        ("usuario_final", ["tickets:ver", "empresa:configurar"]),
        ("agente_n1", ["tickets:ver"]),
        ("administrador", ["tickets:ver", "empresa:configurar"]),
    ],
)
def test_reader_scope_sees_only_published_company_articles_in_search_and_solutions(
    signed_client, every_state_and_audience, url, role, permissions
):
    client = signed_client({"rol": role, "permisos": permissions})
    expected = str(every_state_and_audience["publicado", "empresa"].pk)
    body = client.get(url, {"q": "conexiones"}).json()
    assert body["count"] == 1
    assert [item["id"] for item in body["results"]] == [expected]
    paged = client.get(url, {"q": "conexiones", "page_size": 1}).json()
    assert paged["count"] == 1 and paged["next"] is None
    for row in every_state_and_audience.values():
        detail = client.get(article_url(row.pk))
        assert detail.status_code == (200 if str(row.pk) == expected else 404)


@pytest.mark.parametrize(
    ("role", "count"), [("agente_n1", 2), ("agente_n2", 6), ("administrador", 6)]
)
def test_support_search_counts_after_visibility(
    signed_client, every_state_and_audience, role, count
):
    client = signed_client(
        {"rol": role, "permisos": SCOPES if count == 2 else [*SCOPES, "tickets:resolver"]}
    )
    body = client.get(ARTICLES_URL, {"q": "conexiones", "page_size": 1}).json()
    assert body["count"] == count
    solutions = client.get(SOLUTIONS_URL, {"q": "conexiones"}).json()
    assert solutions["count"] == 2  # Soluciones: solo publicados, aunque haya acceso editorial.


@pytest.mark.parametrize(
    ("change", "target"),
    [
        ("publicar", "own_draft"),
        ("archivar", "own_draft"),
        ("archivar", "published"),
        ("audiencia", "own_draft"),
        ("audiencia_alta", None),
    ],
)
def test_n1_cannot_publish_archive_or_change_audience_and_nothing_changes(
    signed_client, change, target
):
    n1 = signed_client({"rol": "agente_n1", "permisos": SCOPES})
    rows = {
        "own_draft": ArticleFactory(author_id=n1.identity_subject),
        "published": ArticleFactory(status="publicado", visibility="soporte"),
    }
    before = snapshot()
    if change == "audiencia_alta":
        response = n1.post(ARTICLES_URL, {"visibilidad": "empresa"}, format="json")
    elif change == "audiencia":
        response = n1.patch(article_url(rows[target].pk), {"visibilidad": "empresa"}, format="json")
    else:
        response = n1.post(f"{article_url(rows[target].pk)}{change}/", {}, format="json")
    assert response.status_code == 403
    assert snapshot() == before


def test_admin_uses_and_votes_only_on_its_own_interactions(signed_client, stack):
    admin = signed_client({"rol": "administrador", "permisos": [*SCOPES, "empresa:configurar"]})
    usage = article_url(stack.published.pk) + "usos/"
    other_usage = ArticleUsage.objects.get(interaction_id=stack.interaction)
    other_vote = ArticleFeedback.objects.values().get(usage=other_usage)

    # Mismo UUID de interacción: se registra un uso propio del admin, no el ajeno.
    response = admin.post(usage, {"interaccion_id": stack.interaction}, format="json")
    assert response.status_code == 201
    own = ArticleUsage.objects.exclude(pk=other_usage.pk).get()
    assert str(own.actor_id) == admin.identity_subject and own.company == STACK

    vote = f"{usage}{stack.interaction}/valoracion/"
    assert admin.put(vote, {"util": False}, format="json").status_code == 201
    assert ArticleFeedback.objects.values().get(usage=other_usage) == other_vote
    assert ArticleFeedback.objects.get(usage=own).is_helpful is False

    foreign_interaction = str(uuid4())
    ArticleUsage.objects.create(
        article=stack.published,
        actor_id=uuid4(),
        company=STACK,
        interaction_id=foreign_interaction,
    )
    before = snapshot()
    response = admin.put(f"{usage}{foreign_interaction}/valoracion/", {"util": True}, format="json")
    assert response.status_code == 404
    assert snapshot() == before
