"""HTTP de búsqueda; sin PR315/política acordada permanece cerrado."""

from types import SimpleNamespace

from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_serializer,
)
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.permissions import BasePermission
from rest_framework.views import APIView

from articles.models import Article
from articles.search import search_articles
from articles.serializers import CATEGORY_CODE, ArticleReadSerializer
from articles.views import ArticleViewSet
from core.identity import AccessAuthentication, Identity
from core.pagination import StandardPagination
from core.schemas import INVALID_DATA, NOT_FOUND, UNAVAILABLE, ErrorSerializer


@extend_schema_serializer(component_name="ArticuloPublicado")
class PublishedReadSerializer(ArticleReadSerializer):
    estado = serializers.ChoiceField(choices=["publicado"], read_only=True)
    categoria = serializers.CharField(source="category_id", read_only=True)
    autor_id = serializers.UUIDField(source="author_id", read_only=True)
    publicado_en = serializers.DateTimeField(source="published_at", read_only=True)


class SolutionsPageSerializer(serializers.Serializer):
    count = serializers.IntegerField(min_value=0)
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = PublishedReadSerializer(many=True)


ERRORS = {
    400: INVALID_DATA,
    401: OpenApiResponse(ErrorSerializer),
    403: OpenApiResponse(ErrorSerializer),
    404: NOT_FOUND,
    503: UNAVAILABLE,
}


def policy_context(request, operation):
    view = SimpleNamespace(operation=operation)
    return SimpleNamespace(user=request.user, parser_context={"view": view}), view


class SearchPermission(BasePermission):
    def has_permission(self, request, view):
        if not isinstance(request.user, Identity) or not request.user.is_authenticated:
            return False
        try:
            from articles.access import ArticlePermission, article_scope
            from core.permissions import OperationPermission
        except ImportError:
            return False  # Nunca invocar AllowAll/visible_articles provisional.
        principal, context = policy_context(request, view.search_operation)
        return bool(
            issubclass(ArticlePermission, OperationPermission)
            and article_scope(principal, context)
            and ArticlePermission().has_permission(principal, context)
        )


def query_results(request, operation, solutions=False):
    allowed = {"q", "categoria", "page", "page_size"} | (set() if solutions else {"estado"})
    errors = {
        p: "Parámetro desconocido o repetido."
        for p in request.query_params
        if p not in allowed or len(request.query_params.getlist(p)) != 1
    }
    if solutions and "q" not in request.query_params:
        errors["q"] = "Este parámetro es obligatorio."
    if errors:
        raise serializers.ValidationError(errors)
    # Valida límites antes de consultar; no recorta silenciosamente page_size.
    for name in ("page", "page_size"):
        if name in request.query_params:
            value = request.query_params[name]
            digits = value.lstrip("0")
            if not value.isascii() or not value.isdigit() or not digits:
                raise serializers.ValidationError({name: "Debe ser un entero positivo."})
            # Más de 9 cifras no se convierte (int() de un texto enorme fallaría): una página
            # así está fuera de rango (404, como cualquier otra) y un tamaño, por encima de 100.
            if name == "page" and len(digits) > 9:
                raise NotFound(StandardPagination.invalid_page_message)
            if name == "page_size" and (len(digits) > 9 or int(digits) > 100):
                raise serializers.ValidationError({name: "El máximo es 100."})
    from articles.access import visible_articles

    principal, _ = policy_context(request, operation)
    rows = visible_articles(principal, Article.objects.all())
    if solutions:
        rows = rows.filter(status=Article.Status.PUBLISHED)
    if "estado" in request.query_params:
        state = request.query_params["estado"]
        if state not in Article.Status.values:
            raise serializers.ValidationError({"estado": "Valor no permitido."})
        rows = rows.filter(status=state)
    if "categoria" in request.query_params:
        code = request.query_params["categoria"]
        if not CATEGORY_CODE.fullmatch(code):
            raise serializers.ValidationError({"categoria": "Código inválido."})
        rows = rows.filter(category_id=code)
    if "q" in request.query_params:
        text = serializers.CharField(max_length=200, trim_whitespace=False).run_validation(
            request.query_params["q"]
        )
        if not text.strip():
            raise serializers.ValidationError({"q": "Escribe texto no blanco."})
        rows = search_articles(rows, text)
    else:
        rows = rows.order_by("-updated_at", "id")
    paginator = StandardPagination()
    page = paginator.paginate_queryset(rows, request)
    return paginator.get_paginated_response(ArticleReadSerializer(page, many=True).data)


class SearchArticleViewSet(ArticleViewSet):
    search_operation = "articles.list"

    def initialize_request(self, request, *args, **kwargs):
        if self.action_map.get(request.method.lower()) == "list" or (
            request.method == "OPTIONS" and self.action_map.get("get") == "list"
        ):
            self.authentication_classes = [AccessAuthentication]
        return super().initialize_request(request, *args, **kwargs)

    def get_permissions(self):
        guarded = self.action == "list" or (
            self.action == "metadata" and self.action_map.get("get") == "list"
        )
        return [SearchPermission()] if guarded else super().get_permissions()

    @extend_schema(
        operation_id="listarArticulos",
        parameters=[
            OpenApiParameter("q", str),
            OpenApiParameter("categoria", str),
            OpenApiParameter("estado", str, enum=Article.Status.values),
        ],
        responses={200: ArticleReadSerializer, **ERRORS},
    )
    def list(self, request, *args, **kwargs):
        return query_results(request, self.search_operation)


class SolutionsView(APIView):
    authentication_classes = [AccessAuthentication]
    permission_classes = [SearchPermission]
    search_operation = "solutions.list"

    @extend_schema(
        operation_id="consultarSoluciones",
        parameters=[
            OpenApiParameter("q", str, required=True),
            OpenApiParameter("categoria", str),
            OpenApiParameter("page", int),
            OpenApiParameter("page_size", int),
        ],
        responses={200: SolutionsPageSerializer, **ERRORS},
    )
    def get(self, request):
        return query_results(request, self.search_operation, solutions=True)
