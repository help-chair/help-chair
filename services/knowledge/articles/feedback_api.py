"""Valoración por uso propio; autorización canónica cerrada, sin política alternativa."""

from django.db import ProgrammingError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_serializer,
)
from rest_framework import serializers
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from articles.models import Article, ArticleFeedback, ArticleUsage
from articles.usage_api import ClosedUsageSerializer, UsagePermission, UsageUnavailable
from core.audit import record_write
from core.identity import AccessAuthentication
from core.schemas import INVALID_DATA, NOT_FOUND, UNAVAILABLE, ErrorSerializer


@extend_schema_serializer(component_name="ValoracionEscribir")
class FeedbackInput(ClosedUsageSerializer):
    util = serializers.BooleanField(source="is_helpful")

    def to_internal_value(self, data):
        if not isinstance(data, dict) or set(data) != {"util"} or type(data["util"]) is not bool:
            raise serializers.ValidationError(
                {"non_field_errors": "Envía solo util booleano JSON."}
            )
        return super().to_internal_value(data)


@extend_schema_serializer(component_name="ValoracionRegistrada")
class FeedbackRead(ClosedUsageSerializer):
    articulo_id = serializers.UUIDField(source="usage.article_id")
    interaccion_id = serializers.UUIDField(source="usage.interaction_id")
    util = serializers.BooleanField(source="is_helpful")
    creado_en = serializers.DateTimeField(source="created_at")
    actualizado_en = serializers.DateTimeField(source="updated_at")


class FeedbackView(APIView):
    authentication_classes = [AccessAuthentication]
    # Reutiliza guarda de uso: consulta la operación de ESTA vista y el scope real.
    permission_classes = [UsagePermission]
    parser_classes = [JSONParser]
    operation = "articles.feedback"
    http_method_names = ["put", "options"]

    @extend_schema(
        operation_id="registrarValoracionArticulo",
        parameters=[
            OpenApiParameter(name, OpenApiTypes.UUID, OpenApiParameter.PATH)
            for name in ("id", "interaccion_id")
        ],
        request=FeedbackInput,
        responses={
            200: FeedbackRead,
            201: FeedbackRead,
            400: INVALID_DATA,
            401: OpenApiResponse(ErrorSerializer),
            403: OpenApiResponse(ErrorSerializer),
            404: NOT_FOUND,
            503: UNAVAILABLE,
        },
    )
    def put(self, request, id, interaccion_id):
        data = FeedbackInput(data=request.data)
        data.is_valid(raise_exception=True)
        identifier = serializers.UUIDField().run_validation(id)
        interaction = serializers.UUIDField().run_validation(interaccion_id)
        if str(interaction) != interaccion_id.lower() or request.query_params:
            raise serializers.ValidationError("Usa UUID con guiones y sin parámetros de consulta.")
        from articles.access import visible_articles

        try:
            with transaction.atomic():
                article = get_object_or_404(
                    visible_articles(request, Article.objects.all())
                    .filter(status=Article.Status.PUBLISHED)
                    .select_for_update(),
                    pk=identifier,
                )
                usage = get_object_or_404(
                    ArticleUsage.objects.select_for_update(),
                    article=article,
                    actor_id=request.user.id,
                    company=request.user.company,
                    interaction_id=interaction,
                )
                record = ArticleFeedback.objects.select_for_update().filter(usage=usage).first()
                created = record is None
                if created:
                    now = timezone.now()
                    record = ArticleFeedback.objects.create(
                        usage=usage,
                        is_helpful=data.validated_data["is_helpful"],
                        created_at=now,
                        updated_at=now,
                    )
                elif record.is_helpful != data.validated_data["is_helpful"]:
                    record.is_helpful = data.validated_data["is_helpful"]
                    record.updated_at = timezone.now()
                    record.save(update_fields=["is_helpful", "updated_at"])
                body = FeedbackRead(record).data
                record_write(request, self.operation, record.pk)
        except ProgrammingError as error:
            if getattr(error.__cause__, "sqlstate", None) == "42P01":
                raise UsageUnavailable() from None
            raise
        return Response(body, status=201 if created else 200)
