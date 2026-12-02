"""Métricas de uso y valoración (#266, parte A) en PostgreSQL con datos SINTÉTICOS conocidos."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.utils import timezone as django_timezone
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from articles.metrics import (
    MAX_DAYS,
    MetricsRangeError,
    MetricValues,
    article_metrics,
    metric_articles,
    parse_range,
    request_company,
    summary,
)
from articles.models import Article, ArticleFeedback, ArticleUsage
from core.identity import Identity
from tests import test_usage_http as usage_tests
from tests.factories import ArticleFactory

pytestmark = pytest.mark.django_db
COMPANY = "empresa-sintetica"
signed = usage_tests.signed
reader = usage_tests.reader


def at(text):
    return datetime.fromisoformat(text)


def use(article, recorded_at, helpful=None, company=COMPANY, voted_at=None):
    """Una interacción sintética, con su valoración vigente opcional."""
    usage = ArticleUsage.objects.create(
        article=article,
        actor_id=uuid4(),
        company=company,
        interaction_id=uuid4(),
        recorded_at=recorded_at,
    )
    if helpful is not None:
        moment = voted_at or recorded_at
        ArticleFeedback.objects.create(
            usage=usage, is_helpful=helpful, created_at=moment, updated_at=moment
        )
    return usage


def all_articles():
    return Article.objects.all()


def published(**changes):
    return ArticleFactory(status="publicado", **changes)


# --- Rango: días UTC inclusivos, obligatorios, máximo 366 -----------------------------------------


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        ("2026-11-01", "2026-11-01", (date(2026, 11, 1), date(2026, 11, 1))),
        ("2026-11-01", "2026-11-30", (date(2026, 11, 1), date(2026, 11, 30))),
        (date(2026, 1, 1), date(2026, 12, 31), (date(2026, 1, 1), date(2026, 12, 31))),
        ("2028-01-01", "2028-12-31", (date(2028, 1, 1), date(2028, 12, 31))),  # 366 días
    ],
)
def test_valid_ranges(start, end, expected):
    assert parse_range(start, end) == expected


@pytest.mark.parametrize(
    ("start", "end", "fields"),
    [
        (None, "2026-11-01", {"desde"}),
        ("2026-11-01", None, {"hasta"}),
        ("", "", {"desde", "hasta"}),
        ("2026-1-01", "2026-11-01", {"desde"}),
        ("20261101", "2026-11-02", {"desde"}),
        (" 2026-11-01", "2026-11-02", {"desde"}),
        ("2026-11-01T00:00:00Z", "2026-11-02", {"desde"}),
        ("2026-02-30", "2026-03-01", {"desde"}),
        ("2026-11-01", "2026-13-01", {"hasta"}),
        (datetime(2026, 11, 1, tzinfo=UTC), "2026-11-02", {"desde"}),
        (20261101, "2026-11-02", {"desde"}),
        ("2026-11-02", "2026-11-01", {"hasta"}),
        ("2026-01-01", "2027-01-02", {"hasta"}),  # 367 días
    ],
)
def test_invalid_ranges_report_the_parameter(start, end, fields):
    with pytest.raises(MetricsRangeError) as failure:
        parse_range(start, end)
    assert set(failure.value.fields) == fields
    assert all(isinstance(message, str) and message for message in failure.value.fields.values())


def test_maximum_range_is_366_days():
    start = date(2026, 1, 1)
    assert parse_range(start, start + timedelta(days=MAX_DAYS - 1))
    with pytest.raises(MetricsRangeError):
        parse_range(start, start + timedelta(days=MAX_DAYS))


# --- Denominador cero y porcentaje --------------------------------------------------------------


def test_no_usages_gives_zeros_and_no_percentage():
    result = summary(COMPANY, "2026-11-01", "2026-11-03", all_articles())
    assert result.totals == MetricValues()
    assert result.totals.helpful_percentage is None
    assert list(article_metrics(COMPANY, "2026-11-01", "2026-11-03", all_articles())) == []


def test_usages_without_feedback_have_no_percentage():
    article = published()
    use(article, at("2026-11-01T10:00:00+00:00"))
    use(article, at("2026-11-01T11:00:00+00:00"))
    totals = summary(COMPANY, "2026-11-01", "2026-11-01", all_articles()).totals
    assert totals == MetricValues(usage_count=2)
    assert totals.helpful_percentage is None


@pytest.mark.parametrize(
    ("helpful", "unhelpful", "expected"),
    [
        (1, 0, Decimal("100.0")),
        (0, 3, Decimal("0.0")),
        (2, 1, Decimal("66.7")),
        (1, 5, Decimal("16.7")),
        (1, 15, Decimal("6.3")),  # 6.25: redondeo ROUND_HALF_UP, no bancario.
    ],
)
def test_helpful_percentage_uses_current_feedback_only(helpful, unhelpful, expected):
    article = published()
    moment = at("2026-11-05T12:00:00+00:00")
    for value, count in ((True, helpful), (False, unhelpful)):
        for _ in range(count):
            use(article, moment, helpful=value)
    use(article, moment)  # Uso sin valoración: no entra en el denominador.
    totals = summary(COMPANY, "2026-11-05", "2026-11-05", all_articles()).totals
    assert totals == MetricValues(helpful + unhelpful + 1, helpful + unhelpful, helpful, unhelpful)
    assert totals.helpful_percentage == expected


# --- Cambio de voto y reentrega idempotente (API real de #263/#264) -------------------------------


@pytest.fixture
def voter(reader, monkeypatch):
    from articles.access import ARTICLE_SCOPES
    from core.permissions import OPERATION_PERMISSIONS

    # Asociación de ensayo, como en test_feedback_http: no es una matriz adoptada.
    monkeypatch.setitem(OPERATION_PERMISSIONS, "articles.feedback", frozenset({"tickets:ver"}))
    monkeypatch.setitem(ARTICLE_SCOPES, "articles.feedback", frozenset({"empresa"}))
    return reader


def today_range():
    today = django_timezone.now().astimezone(UTC).date()
    return today - timedelta(days=1), today + timedelta(days=1)


def test_redelivered_usage_is_counted_once(voter, settings):
    company = settings.ACCESS_IDENTITY["company"]
    article = usage_tests.published()
    payload = usage_tests.data()
    first = voter.post(usage_tests.url(article), payload, format="json")
    again = voter.post(usage_tests.url(article), payload, format="json")
    assert (first.status_code, again.status_code) == (201, 200)
    start, end = today_range()
    assert summary(company, start, end, all_articles()).totals.usage_count == 1
    assert (
        voter.post(usage_tests.url(article), usage_tests.data(), format="json").status_code == 201
    )
    assert summary(company, start, end, all_articles()).totals.usage_count == 2


def test_vote_change_keeps_one_feedback_with_its_current_value(voter, settings):
    company = settings.ACCESS_IDENTITY["company"]
    article = usage_tests.published()
    payload = usage_tests.data()
    assert voter.post(usage_tests.url(article), payload, format="json").status_code == 201
    vote = f"{usage_tests.url(article)}{payload['interaccion_id']}/valoracion/"
    start, end = today_range()

    assert voter.put(vote, {"util": True}, format="json").status_code == 201
    assert voter.put(vote, {"util": True}, format="json").status_code == 200
    assert summary(company, start, end, all_articles()).totals == MetricValues(1, 1, 1, 0)

    assert voter.put(vote, {"util": False}, format="json").status_code == 200
    totals = summary(company, start, end, all_articles()).totals
    assert totals == MetricValues(1, 1, 0, 1)
    assert totals.helpful_percentage == Decimal("0.0")


def test_feedback_counts_on_the_day_of_its_usage_even_if_changed_later():
    article = published()
    usage = use(article, at("2026-11-01T09:00:00+00:00"), helpful=True)
    ArticleFeedback.objects.filter(usage=usage).update(
        is_helpful=False, updated_at=at("2026-11-20T09:00:00+00:00")
    )
    first_day = summary(COMPANY, "2026-11-01", "2026-11-01", all_articles())
    assert first_day.totals == MetricValues(1, 1, 0, 1)
    assert summary(COMPANY, "2026-11-20", "2026-11-20", all_articles()).totals == MetricValues()


# --- Límites UTC y días vacíos --------------------------------------------------------------------


def test_utc_day_boundaries():
    article = published()
    inside = [
        "2026-11-01T00:00:00+00:00",
        "2026-11-15T12:00:00+00:00",
        "2026-11-30T23:59:59.999999+00:00",
        "2026-11-30T17:59:59-06:00",  # 23:59:59Z
    ]
    outside = [
        "2026-10-31T23:59:59.999999+00:00",
        "2026-12-01T00:00:00+00:00",
        "2026-11-30T18:00:00-06:00",  # 2026-12-01T00:00Z
        "2026-11-01T01:00:00+02:00",  # 2026-10-31T23:00Z
    ]
    for moment in inside + outside:
        use(article, at(moment))
    assert summary(COMPANY, "2026-11-01", "2026-11-30", all_articles()).totals.usage_count == 4


def test_local_offsets_fall_on_their_utc_day():
    article = published()
    use(article, at("2026-11-01T20:00:00-06:00"))  # 2026-11-02T02:00Z
    days = summary(COMPANY, "2026-11-01", "2026-11-02", all_articles()).days
    assert [(item.day, item.values.usage_count) for item in days] == [
        (date(2026, 11, 1), 0),
        (date(2026, 11, 2), 1),
    ]


def test_every_day_of_the_range_is_present_and_empty_days_are_zero():
    article = published()
    use(article, at("2026-11-01T08:00:00+00:00"), helpful=True)
    use(article, at("2026-11-04T08:00:00+00:00"), helpful=False)
    use(article, at("2026-11-04T09:00:00+00:00"))
    result = summary(COMPANY, "2026-11-01", "2026-11-05", all_articles())
    assert (result.start, result.end) == (date(2026, 11, 1), date(2026, 11, 5))
    assert [item.day for item in result.days] == [date(2026, 11, d) for d in range(1, 6)]
    assert [item.values for item in result.days] == [
        MetricValues(1, 1, 1, 0),
        MetricValues(),
        MetricValues(),
        MetricValues(2, 1, 0, 1),
        MetricValues(),
    ]
    assert [item.values.helpful_percentage for item in result.days] == [
        Decimal("100.0"),
        None,
        None,
        Decimal("0.0"),
        None,
    ]
    assert result.totals == MetricValues(3, 2, 1, 1)


def test_full_year_series_has_one_entry_per_day():
    result = summary(COMPANY, "2028-01-01", "2028-12-31", all_articles())
    assert len(result.days) == MAX_DAYS
    assert {item.values for item in result.days} == {MetricValues()}


# --- Aislamiento por empresa y artículos no visibles ----------------------------------------------


def test_other_company_usages_are_never_counted():
    article = published()
    moment = at("2026-11-10T10:00:00+00:00")
    use(article, moment, helpful=True)
    use(article, moment, helpful=False, company="otra-empresa")
    use(article, moment, company="otra-empresa")
    assert summary(COMPANY, "2026-11-10", "2026-11-10", all_articles()).totals == MetricValues(
        1, 1, 1, 0
    )
    other = summary("otra-empresa", "2026-11-10", "2026-11-10", all_articles())
    assert other.totals == MetricValues(2, 1, 0, 1)
    rows = list(article_metrics(COMPANY, "2026-11-10", "2026-11-10", all_articles()))
    assert [row["usage_count"] for row in rows] == [1]


@pytest.mark.parametrize("company", [None, "", "   ", 123])
def test_missing_company_counts_nothing(company):
    use(published(), at("2026-11-10T10:00:00+00:00"), helpful=True)
    assert summary(company, "2026-11-10", "2026-11-10", all_articles()).totals == MetricValues()
    assert list(article_metrics(company, "2026-11-10", "2026-11-10", all_articles())) == []


def test_articles_outside_the_given_queryset_are_excluded_everywhere():
    visible = published(visibility=Article.Visibility.COMPANY)
    hidden = published(visibility=Article.Visibility.SUPPORT)
    moment = at("2026-11-10T10:00:00+00:00")
    use(visible, moment, helpful=True)
    use(hidden, moment, helpful=False)
    use(hidden, moment)
    allowed = Article.objects.filter(visibility=Article.Visibility.COMPANY)
    result = summary(COMPANY, "2026-11-10", "2026-11-10", allowed)
    assert result.totals == MetricValues(1, 1, 1, 0)
    assert result.days[0].values == MetricValues(1, 1, 1, 0)
    rows = list(article_metrics(COMPANY, "2026-11-10", "2026-11-10", allowed))
    assert [row["article_id"] for row in rows] == [visible.pk]


def metrics_request(user, operation="articles.metrics"):
    request = Request(
        APIRequestFactory().get("/"),
        parser_context={"view": SimpleNamespace(operation=operation)},
    )
    request.user = user
    return request


def identity(permissions=("tickets:ver",)):
    return Identity(str(uuid4()), COMPANY, "agente_n2", frozenset(permissions))


@pytest.fixture
def articles_by_audience():
    return {
        "empresa": published(visibility=Article.Visibility.COMPANY),
        "soporte": published(visibility=Article.Visibility.SUPPORT),
        "borrador": ArticleFactory(status="borrador"),
        "archivado": ArticleFactory(status="archivado"),
    }


def test_without_a_matrix_entry_no_article_is_visible(articles_by_audience):
    # Producción: "articles.metrics" no existe en la matriz; falla cerrado.
    assert not metric_articles(metrics_request(identity())).exists()


def test_support_scope_sees_every_article(articles_by_audience, monkeypatch):
    from articles.access import ARTICLE_SCOPES
    from core.permissions import OPERATION_PERMISSIONS

    # Asociación de ensayo exclusiva de esta prueba; no es una matriz acordada.
    monkeypatch.setitem(OPERATION_PERMISSIONS, "articles.metrics", frozenset({"tickets:ver"}))
    monkeypatch.setitem(ARTICLE_SCOPES, "articles.metrics", frozenset({"soporte"}))
    request = metrics_request(identity())
    assert set(metric_articles(request)) == set(articles_by_audience.values())
    assert request_company(request) == COMPANY


def test_company_scope_alone_is_not_enough_for_metrics(articles_by_audience, monkeypatch):
    from articles.access import ARTICLE_SCOPES
    from core.permissions import OPERATION_PERMISSIONS

    monkeypatch.setitem(OPERATION_PERMISSIONS, "articles.metrics", frozenset({"tickets:ver"}))
    monkeypatch.setitem(ARTICLE_SCOPES, "articles.metrics", frozenset({"empresa"}))
    assert not metric_articles(metrics_request(identity())).exists()


def test_missing_permission_or_identity_sees_nothing(articles_by_audience, monkeypatch):
    from articles.access import ARTICLE_SCOPES
    from core.permissions import OPERATION_PERMISSIONS

    monkeypatch.setitem(OPERATION_PERMISSIONS, "articles.metrics", frozenset({"tickets:atender"}))
    monkeypatch.setitem(ARTICLE_SCOPES, "articles.metrics", frozenset({"soporte"}))
    assert not metric_articles(metrics_request(identity(("tickets:ver",)))).exists()
    anonymous = metrics_request(SimpleNamespace(is_authenticated=True, company=COMPANY))
    assert not metric_articles(anonymous).exists()
    assert request_company(anonymous) is None
    no_view = Request(APIRequestFactory().get("/"))
    no_view.user = identity()
    assert not metric_articles(no_view).exists()


# --- Filas por artículo: orden estable, sin identidades -------------------------------------------


def test_article_rows_are_ordered_by_usage_then_id_and_exclude_unused_articles():
    busy, *tied = (published() for _ in range(4))
    archived = ArticleFactory(status="archivado")
    unused = published()
    moment = at("2026-11-10T10:00:00+00:00")
    for _ in range(3):
        use(busy, moment, helpful=True)
    for article in tied:
        use(article, moment, helpful=True)
    use(archived, moment, helpful=False)
    use(archived, moment)
    use(unused, at("2026-10-01T10:00:00+00:00"))  # Solo tiene usos fuera del rango.

    rows = list(article_metrics(COMPANY, "2026-11-10", "2026-11-10", all_articles()))
    # Más usos primero; los empates, por UUID ascendente (orden de PostgreSQL para uuid).
    expected = [busy.pk, archived.pk, *sorted(article.pk for article in tied)]
    assert [row["article_id"] for row in rows] == expected
    assert [row["usage_count"] for row in rows] == [3, 2, 1, 1, 1]
    assert rows == list(article_metrics(COMPANY, "2026-11-10", "2026-11-10", all_articles()))
    archived_row = rows[1]
    assert (archived_row["title"], archived_row["status"]) == (archived.title, "archivado")
    assert MetricValues.from_row(archived_row) == MetricValues(2, 1, 0, 1)
    assert MetricValues.from_row(archived_row).helpful_percentage == Decimal("0.0")


def test_results_never_expose_individual_identities():
    article = published()
    usage = use(article, at("2026-11-10T10:00:00+00:00"), helpful=True)
    [row] = article_metrics(COMPANY, "2026-11-10", "2026-11-10", all_articles())
    assert set(row) == {
        "article_id",
        "title",
        "status",
        "usage_count",
        "feedback_count",
        "helpful_count",
        "unhelpful_count",
    }
    result = summary(COMPANY, "2026-11-10", "2026-11-10", all_articles())
    text = repr(result) + repr(row)
    for private in (usage.actor_id, usage.interaction_id, COMPANY):
        assert str(private) not in text


def test_results_are_stable_across_repeated_queries():
    first, second = published(), published()
    for article, moment in (
        (first, "2026-11-01T10:00:00+00:00"),
        (second, "2026-11-01T10:00:00+00:00"),
        (second, "2026-11-03T23:59:59+00:00"),
    ):
        use(article, at(moment), helpful=article is first)
    runs = [
        (
            summary(COMPANY, "2026-11-01", "2026-11-03", all_articles()),
            list(article_metrics(COMPANY, "2026-11-01", "2026-11-03", all_articles())),
        )
        for _ in range(3)
    ]
    assert runs[0] == runs[1] == runs[2]


def test_non_utc_session_timezone_does_not_move_days(settings):
    settings.TIME_ZONE = "America/Mexico_City"
    use(published(), at("2026-11-02T03:00:00+00:00"))  # 21:00 del día 1 en Ciudad de México
    days = summary(COMPANY, "2026-11-01", "2026-11-02", all_articles()).days
    assert [item.values.usage_count for item in days] == [0, 1]
