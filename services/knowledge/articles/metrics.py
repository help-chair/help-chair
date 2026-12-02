"""Métricas agregadas de uso y valoración (#266, parte A).

Solo cálculo: no hay rutas, vistas ni operación en la matriz de permisos. Las definiciones
y lo pendiente para exponerlas están en docs/usage-metrics.md.
"""

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Count, F, Q
from django.db.models.functions import TruncDate

from articles.access import article_scope, visible_articles
from articles.models import Article, ArticleUsage
from core.identity import Identity

MAX_DAYS = 366
DAY = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
COUNTS = {
    "usage_count": Count("pk"),
    "feedback_count": Count("feedback"),
    "helpful_count": Count("feedback", filter=Q(feedback__is_helpful=True)),
    "unhelpful_count": Count("feedback", filter=Q(feedback__is_helpful=False)),
}


class MetricsRangeError(ValueError):
    """Rango inválido; ``fields`` usa los nombres de parámetro propuestos (desde/hasta)."""

    def __init__(self, fields):
        super().__init__("Rango de fechas inválido.")
        self.fields = fields


@dataclass(frozen=True)
class MetricValues:
    usage_count: int = 0
    feedback_count: int = 0
    helpful_count: int = 0
    unhelpful_count: int = 0

    @classmethod
    def from_row(cls, row):
        return cls(**{name: row.get(name) or 0 for name in COUNTS})

    @property
    def helpful_percentage(self):
        """Porcentaje útil con un decimal; None si no hay valoraciones (denominador cero)."""
        if not self.feedback_count:
            return None
        value = Decimal(100 * self.helpful_count) / Decimal(self.feedback_count)
        return value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class DailyMetrics:
    day: date
    values: MetricValues


@dataclass(frozen=True)
class MetricsSummary:
    start: date
    end: date
    totals: MetricValues
    days: tuple[DailyMetrics, ...]


def _day(value, name):
    if isinstance(value, datetime) or not isinstance(value, date | str):
        raise MetricsRangeError({name: "Usa una fecha AAAA-MM-DD."})
    if isinstance(value, date):
        return value
    if not DAY.fullmatch(value):
        raise MetricsRangeError({name: "Usa una fecha AAAA-MM-DD."})
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise MetricsRangeError({name: "La fecha no existe."}) from None


def parse_range(start, end):
    """Días UTC inclusivos, ambos obligatorios, de 1 a ``MAX_DAYS`` días."""
    errors = {}
    days = {}
    for name, value in (("desde", start), ("hasta", end)):
        if value is None or value == "":
            errors[name] = "Este parámetro es obligatorio."
            continue
        try:
            days[name] = _day(value, name)
        except MetricsRangeError as error:
            errors.update(error.fields)
    if errors:
        raise MetricsRangeError(errors)
    if days["hasta"] < days["desde"]:
        raise MetricsRangeError({"hasta": "Debe ser igual o posterior a desde."})
    if (days["hasta"] - days["desde"]).days + 1 > MAX_DAYS:
        raise MetricsRangeError({"hasta": f"El rango no puede superar {MAX_DAYS} días."})
    return days["desde"], days["hasta"]


def _usages(company, start, end, articles):
    start, end = parse_range(start, end)
    lower = datetime.combine(start, time.min, tzinfo=UTC)
    upper = datetime.combine(end + timedelta(days=1), time.min, tzinfo=UTC)
    if not isinstance(company, str) or not company.strip():
        return start, end, ArticleUsage.objects.none()
    rows = ArticleUsage.objects.filter(
        company=company,
        recorded_at__gte=lower,
        recorded_at__lt=upper,
        article__in=articles.values("pk"),
    )
    return start, end, rows


def summary(company, start, end, articles):
    """Totales y serie diaria completa; las valoraciones cuentan en el día de su uso."""
    start, end, rows = _usages(company, start, end, articles)
    totals = MetricValues.from_row(rows.aggregate(**COUNTS))
    by_day = {
        row["day"]: MetricValues.from_row(row)
        for row in rows.annotate(day=TruncDate("recorded_at", tzinfo=UTC))
        .values("day")
        .annotate(**COUNTS)
        .order_by("day")
    }
    days = tuple(
        DailyMetrics(day, by_day.get(day, MetricValues()))
        for day in (start + timedelta(days=offset) for offset in range((end - start).days + 1))
    )
    return MetricsSummary(start, end, totals, days)


def article_metrics(company, start, end, articles):
    """Filas por artículo con al menos un uso en el rango, ordenadas de forma estable.

    Devuelve un queryset de diccionarios (paginable): ``article_id``, ``title``,
    ``status`` y los conteos; ``MetricValues.from_row`` calcula el porcentaje.
    """
    _, _, rows = _usages(company, start, end, articles)
    return (
        rows.values("article_id", title=F("article__title"), status=F("article__status"))
        .annotate(**COUNTS)
        .order_by("-usage_count", "article_id")
    )


def metric_articles(request):
    """Artículos visibles para métricas: exige alcance ``soporte`` de la operación de la vista.

    Sin vista, sin identidad o sin asociación explícita en la matriz devuelve ninguno.
    """
    view = (getattr(request, "parser_context", None) or {}).get("view")
    user = getattr(request, "user", None)
    if view is None or not isinstance(user, Identity):
        return Article.objects.none()
    if "soporte" not in article_scope(request, view):
        return Article.objects.none()
    return visible_articles(request, Article.objects.all())


def request_company(request):
    user = getattr(request, "user", None)
    return user.company if isinstance(user, Identity) else None
