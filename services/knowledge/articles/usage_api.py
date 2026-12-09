"""Confirmaciones explícitas; depende de315/383 y deniega la política provisional."""

from django.apps import apps
from django.db import ProgrammingError, transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.extensions import OpenApiSerializerExtension
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_serializer,
)
from rest_framework import serializers
from rest_framework.exceptions import APIException
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from articles.models import Article
from core.audit import record_write
from core.errors import UNAVAILABLE_DETAIL, Conflict
from core.identity import AccessAuthentication, Identity
from core.schemas import INVALID_DATA, NOT_FOUND, UNAVAILABLE, ErrorSerializer


class UsagePermission(BasePermission):
    def has_permission(self, request, view):
        if not isinstance(request.user, Identity) or not request.user.is_authenticated:
            return False
        try:
            from articles.access import ArticlePermission, article_scope
            from core.permissions import OperationPermission
        except ImportError:
            return False
        return bool(
            isinstance(ArticlePermission, type)
            and issubclass(ArticlePermission, OperationPermission)
            and article_scope(request, view)
            and ArticlePermission().has_permission(request, view)
        )


class ClosedUsageSerializer(serializers.Serializer):
    pass


@extend_schema_serializer(component_name="UsoConfirmar")
class UsageInput(ClosedUsageSerializer):
    interaccion_id = serializers.UUIDField()

    def to_internal_value(self, data):
        if (
            not isinstance(data, dict)
            or set(data) != {"interaccion_id"}
            or not isinstance(data.get("interaccion_id"), str)
        ):
            raise serializers.ValidationError(
                {"non_field_errors": "Envía solo interaccion_id UUID."}
            )
        result = super().to_internal_value(data)
        if str(result["interaccion_id"]) != data["interaccion_id"].lower():
            raise serializers.ValidationError({"interaccion_id": "Usa UUID con guiones."})
        return result


@extend_schema_serializer(component_name="UsoRegistrado")
class UsageRead(ClosedUsageSerializer):
    id = serializers.IntegerField(min_value=1)
    interaccion_id = serializers.UUIDField(source="interaction_id")
    articulo_id = serializers.UUIDField(source="article_id")
    registrado_en = serializers.DateTimeField(source="recorded_at")


class ClosedUsageExtension(OpenApiSerializerExtension):
    target_class = ClosedUsageSerializer
    match_subclasses = True

    def map_serializer(self, auto_schema, direction):
        schema = auto_schema._map_serializer(self.target, direction, bypass_extensions=True)
        schema["additionalProperties"] = False
        if "id" in schema["properties"]:
            schema["properties"]["id"]["format"] = "int64"
        return schema


class UsageUnavailable(APIException):
    status_code = 503
    default_detail = UNAVAILABLE_DETAIL


class UsageView(APIView):
    authentication_classes = [AccessAuthentication]
    permission_classes = [UsagePermission]
    operation = "articles.usage"
    http_method_names = ["post", "options"]

    @extend_schema(
        operation_id="registrarUsoArticulo",
        parameters=[OpenApiParameter("id", OpenApiTypes.UUID, OpenApiParameter.PATH)],
        request=UsageInput,
        responses={
            200: UsageRead,
            201: UsageRead,
            400: INVALID_DATA,
            401: OpenApiResponse(ErrorSerializer),
            403: OpenApiResponse(ErrorSerializer),
            404: NOT_FOUND,
            409: OpenApiResponse(ErrorSerializer),
            503: UNAVAILABLE,
        },
    )
    def post(self, request, id):
        data = UsageInput(data=request.data)
        data.is_valid(raise_exception=True)
        identifier = serializers.UUIDField().run_validation(id)
        if request.query_params:
            raise serializers.ValidationError("Esta acción no acepta parámetros de consulta.")
        try:
            model = apps.get_model("articles", "ArticleUsage")
        except LookupError:
            raise UsageUnavailable() from None
        from articles.access import visible_articles

        with transaction.atomic():
            rows = visible_articles(request, Article.objects.all()).filter(
                status=Article.Status.PUBLISHED
            )
            article = get_object_or_404(rows.select_for_update(), pk=identifier)
            # get_or_create usa savepoint y reconsulta tras la colisión UNIQUE383.
            # Artículo no forma parte de la clave: cambiarlo debe generar409.
            try:
                record, created = model.objects.get_or_create(
                    company=request.user.company,
                    actor_id=request.user.id,
                    interaction_id=data.validated_data["interaccion_id"],
                    defaults={"article": article},
                )
            except ProgrammingError as error:
                if getattr(error.__cause__, "sqlstate", None) == "42P01":
                    raise UsageUnavailable() from None
                raise
            if record.article_id != article.pk:
                raise Conflict(
                    "La interacción ya tiene otro contenido.", error_code="interaccion_en_conflicto"
                )
            body = UsageRead(record).data
            record_write(request, self.operation, record.pk)
        return Response(body, status=201 if created else 200)
