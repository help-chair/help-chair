"""HTTP de métricas (#266, parte B): URLconf real, JWT RS256 y PostgreSQL con datos SINTÉTICOS."""

from datetime import datetime
from uuid import uuid4

import pytest

from articles.models import Article, ArticleFeedback, ArticleUsage
from tests import test_usage_http as usage_tests
from tests.factories import ArticleFactory

pytestmark = pytest.mark.django_db
signed = usage_tests.signed

SUMMARY = "/api/knowledge/v1/metricas/resumen/"
ARTICLES = "/api/knowledge/v1/metricas/articulos/"
RANGE = {"desde": "2026-11-01", "hasta": "2026-11-02"}
SENIOR = ["tickets:ver", "tickets:atender", "tickets:resolver"]


def use(article, company, when="2026-11-01T10:00:00+00:00", helpful=None):
    usage = ArticleUsage.objects.create(
        article=article,
        actor_id=uuid4(),
        company=company,
        interaction_id=uuid4(),
        recorded_at=datetime.fromisoformat(when),
    )
    if helpful is not None:
        moment = usage.recorded_at
        ArticleFeedback.objects.create(
            usage=usage, is_helpful=helpful, created_at=moment, updated_at=moment
        )
    return usage


@pytest.fixture
def company(settings, signed):
    return settings.ACCESS_IDENTITY["company"]


@pytest.fixture
def manager(signed):
    return signed(rol="agente_n2", permisos=SENIOR)


@pytest.fixture
def data(company):
    shared = ArticleFactory(status="publicado", visibility=Article.Visibility.COMPANY)
    support = ArticleFactory(status="publicado", visibility=Article.Visibility.SUPPORT)
    use(shared, company, helpful=True)
    use(shared, company, helpful=False)
    use(shared, company)
    use(support, company, helpful=True)
    use(support, "otra-empresa", helpful=False)  # Otra empresa: nunca cuenta.
    return {"shared": shared, "support": support}


def test_summary_returns_totals_and_every_day(manager, data, assert_contract_schema):
    response = manager.get(SUMMARY, RANGE)
    assert response.status_code == 200
    body = response.json()
    assert_contract_schema(body, "MetricasResumen")
    assert body["zona_horaria"] == "UTC"
    assert body["totales"] == {
        "usos": 4,
        "valoraciones": 3,
        "utiles": 2,
        "no_utiles": 1,
        "porcentaje_util": 66.7,
    }
    assert [day["fecha"] for day in body["por_dia"]] == ["2026-11-01", "2026-11-02"]
    assert body["por_dia"][1] == {
        "fecha": "2026-11-02",
        "usos": 0,
        "valoraciones": 0,
        "utiles": 0,
        "no_utiles": 0,
        "porcentaje_util": None,
    }


def test_articles_are_ordered_and_paginated(manager, data, assert_contract_schema):
    response = manager.get(ARTICLES, {**RANGE, "page_size": 1})
    assert response.status_code == 200
    body = response.json()
    assert_contract_schema(body, "PaginaMetricasArticulos")
    assert body["count"] == 2
    assert body["next"] is not None
    assert body["results"] == [
        {
            "articulo_id": str(data["shared"].pk),
            "titulo": data["shared"].title,
            "estado": "publicado",
            "usos": 3,
            "valoraciones": 2,
            "utiles": 1,
            "no_utiles": 1,
            "porcentaje_util": 50.0,
        }
    ]
    second = manager.get(ARTICLES, {**RANGE, "page_size": 1, "page": 2}).json()
    assert [row["articulo_id"] for row in second["results"]] == [str(data["support"].pk)]


def test_no_individual_identity_is_exposed(manager, data):
    text = (
        manager.get(ARTICLES, RANGE).content.decode() + manager.get(SUMMARY, RANGE).content.decode()
    )
    for usage in ArticleUsage.objects.all():
        assert str(usage.actor_id) not in text
        assert str(usage.interaction_id) not in text


@pytest.mark.parametrize("role", ["usuario_final", "agente_n1", "agente_n2", "administrador"])
def test_capabilities_grant_the_same_access_regardless_of_role(signed, data, role):
    admin = signed(rol=role, permisos=SENIOR)
    assert admin.get(SUMMARY, RANGE).json()["totales"]["usos"] == 4


@pytest.mark.parametrize(
    ("role", "permissions"),
    [
        ("usuario_final", ["tickets:ver"]),
        ("agente_n1", ["tickets:ver", "tickets:atender"]),
        ("agente_n2", ["tickets:ver", "tickets:atender"]),
        ("administrador", ["tickets:ver", "tickets:atender"]),
        ("agente_n2", ["tickets:ver"]),
        ("agente_n2", ["tickets:atender"]),
        ("administrador", ["tickets:ver", "empresa:configurar", "usuarios:administrar"]),
    ],
)
@pytest.mark.parametrize("path", [SUMMARY, ARTICLES])
def test_other_roles_or_missing_scopes_are_forbidden(signed, data, role, permissions, path):
    response = signed(rol=role, permisos=permissions).get(path, RANGE)
    assert response.status_code == 403
    assert response.json()["codigo"] == "no_permitido"


@pytest.mark.parametrize("path", [SUMMARY, ARTICLES])
def test_without_token_is_unauthenticated(client, path):
    response = client.get(path, RANGE)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"].startswith("Bearer")


@pytest.mark.parametrize("path", [SUMMARY, ARTICLES])
def test_other_company_token_is_rejected(signed, path):
    response = signed(rol="agente_n2", permisos=SENIOR, empresa="otra-empresa").get(path, RANGE)
    assert response.status_code == 401


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({}, "desde"),
        ({"desde": "2026-11-01"}, "hasta"),
        ({"desde": "2026-11-02", "hasta": "2026-11-01"}, "hasta"),
        ({"desde": "2026-01-01", "hasta": "2027-01-02"}, "hasta"),
        ({"desde": "2026-02-30", "hasta": "2026-03-01"}, "desde"),
        ({"desde": "01/11/2026", "hasta": "2026-11-02"}, "desde"),
        ({**RANGE, "actor_id": str(uuid4())}, "actor_id"),
    ],
)
@pytest.mark.parametrize("path", [SUMMARY, ARTICLES])
def test_invalid_parameters_are_400(manager, params, field, path):
    response = manager.get(path, params)
    assert response.status_code == 400
    body = response.json()
    assert body["codigo"] == "datos_invalidos"
    assert field in body["campos"]


def test_repeated_parameter_is_400(manager):
    response = manager.get(f"{SUMMARY}?desde=2026-11-01&desde=2026-11-02&hasta=2026-11-02")
    assert response.status_code == 400
    assert "desde" in response.json()["campos"]


def test_summary_does_not_accept_pagination(manager):
    response = manager.get(SUMMARY, {**RANGE, "page": 1})
    assert response.status_code == 400
    assert "page" in response.json()["campos"]


@pytest.mark.parametrize(
    ("params", "status"),
    [({"page": "0"}, 400), ({"page_size": "101"}, 400), ({"page": "9"}, 404)],
)
def test_article_pages_follow_the_list_rules(manager, data, params, status):
    assert manager.get(ARTICLES, {**RANGE, **params}).status_code == status


def test_empty_range_gives_zero_and_empty_list(manager, data):
    params = {"desde": "2025-01-01", "hasta": "2025-01-01"}
    assert manager.get(SUMMARY, params).json()["totales"]["porcentaje_util"] is None
    assert manager.get(ARTICLES, params).json() == {
        "count": 0,
        "next": None,
        "previous": None,
        "results": [],
    }


def test_post_is_not_allowed(manager):
    assert manager.post(SUMMARY, RANGE).status_code == 405
