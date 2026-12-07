"""HTTP de métricas agregadas de uso y valoración (#266, parte B).

Solo conteos: nunca devuelve actor_id, interaction_id ni fechas individuales. La visibilidad
de la política #255 se aplica antes de agregar (``metric_articles``).
"""

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_serializer,
)
from rest_framework import serializers
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from articles.metrics import (
    MetricsRangeError,
    MetricValues,
    article_metrics,
    metric_articles,
    parse_range,
    request_company,
    summary,
)
from articles.models import Article
from articles.search_api import check_page_params
from core.identity import AccessAuthentication, Identity
from core.pagination import StandardPagination
from core.schemas import INVALID_DATA, NOT_FOUND, UNAVAILABLE, ErrorSerializer

OPERATION = "articles.metrics"
RANGE = [
    OpenApiParameter("desde", OpenApiTypes.DATE, OpenApiParameter.QUERY, required=True),
    OpenApiParameter("hasta", OpenApiTypes.DATE, OpenApiParameter.QUERY, required=True),
]
ERRORS = {
    400: INVALID_DATA,
    401: OpenApiResponse(ErrorSerializer),
    403: OpenApiResponse(ErrorSerializer),
    503: UNAVAILABLE,
}


class MetricsPermission(BasePermission):
    def has_permission(self, request, view):
        if not isinstance(request.user, Identity) or not request.user.is_authenticated:
            return False
        from articles.access import ArticlePermission, article_scope

        return bool(
            "soporte" in article_scope(request, view)
            and ArticlePermission().has_permission(request, view)
        )


def values_body(values):
    percentage = values.helpful_percentage
    return {
        "usos": values.usage_count,
        "valoraciones": values.feedback_count,
        "utiles": values.helpful_count,
        "no_utiles": values.unhelpful_count,
        "porcentaje_util": None if percentage is None else float(percentage),
    }


@extend_schema_serializer(component_name="MetricasValores")
class MetricValuesSerializer(serializers.Serializer):
    usos = serializers.IntegerField(min_value=0)
    valoraciones = serializers.IntegerField(min_value=0)
    utiles = serializers.IntegerField(min_value=0)
    no_utiles = serializers.IntegerField(min_value=0)
    porcentaje_util = serializers.FloatField(min_value=0, max_value=100, allow_null=True)


@extend_schema_serializer(component_name="MetricasDia")
class DailyMetricsSerializer(MetricValuesSerializer):
    fecha = serializers.DateField()


@extend_schema_serializer(component_name="MetricasResumen")
class SummarySerializer(serializers.Serializer):
    desde = serializers.DateField()
    hasta = serializers.DateField()
    zona_horaria = serializers.ChoiceField(choices=["UTC"])
    totales = MetricValuesSerializer()
    por_dia = DailyMetricsSerializer(many=True)


@extend_schema_serializer(component_name="MetricasArticulo")
class ArticleMetricsSerializer(MetricValuesSerializer):
    articulo_id = serializers.UUIDField()
    titulo = serializers.CharField(allow_blank=True)
    estado = serializers.ChoiceField(choices=Article.Status.values)


@extend_schema_serializer(component_name="PaginaMetricasArticulos")
class ArticleMetricsPageSerializer(serializers.Serializer):
    count = serializers.IntegerField(min_value=0)
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = ArticleMetricsSerializer(many=True)


def read_range(request, allowed):
    errors = {
        name: "Parámetro desconocido o repetido."
        for name in request.query_params
        if name not in allowed or len(request.query_params.getlist(name)) != 1
    }
    if errors:
        raise serializers.ValidationError(errors)
    start = request.query_params.get("desde")
    end = request.query_params.get("hasta")
    try:
        parse_range(start, end)
    except MetricsRangeError as error:
        raise serializers.ValidationError(error.fields) from None
    return start, end


class MetricsView(APIView):
    authentication_classes = [AccessAuthentication]
    permission_classes = [MetricsPermission]
    operation = OPERATION
    http_method_names = ["get", "options"]


class MetricsSummaryView(MetricsView):
    @extend_schema(
        operation_id="consultarMetricasResumen",
        parameters=RANGE,
        responses={200: SummarySerializer, **ERRORS},
    )
    def get(self, request):
        start, end = read_range(request, {"desde", "hasta"})
        result = summary(request_company(request), start, end, metric_articles(request))
        return Response(
            {
                "desde": result.start.isoformat(),
                "hasta": result.end.isoformat(),
                "zona_horaria": "UTC",
                "totales": values_body(result.totals),
                "por_dia": [
                    {"fecha": day.day.isoformat(), **values_body(day.values)} for day in result.days
                ],
            }
        )


class MetricsArticlesView(MetricsView):
    @extend_schema(
        operation_id="consultarMetricasArticulos",
        parameters=[
            *RANGE,
            OpenApiParameter("page", int),
            OpenApiParameter("page_size", int),
        ],
        responses={200: ArticleMetricsPageSerializer, 404: NOT_FOUND, **ERRORS},
    )
    def get(self, request):
        start, end = read_range(request, {"desde", "hasta", "page", "page_size"})
        check_page_params(request.query_params)
        rows = article_metrics(request_company(request), start, end, metric_articles(request))
        paginator = StandardPagination()
        page = paginator.paginate_queryset(rows, request, view=self)
        return paginator.get_paginated_response(
            [
                {
                    "articulo_id": str(row["article_id"]),
                    "titulo": row["title"],
                    "estado": row["status"],
                    **values_body(MetricValues.from_row(row)),
                }
                for row in page
            ]
        )
