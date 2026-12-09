"""Adaptación HTTP de PR369; depende de la autorización cerrada de PR315."""

from types import SimpleNamespace

from django.core.exceptions import ValidationError as ModelValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.extensions import OpenApiSerializerExtension
from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_serializer
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from articles.editorial import transition_article
from articles.models import Article
from articles.serializers import (
    ARTICLE_JSON_FIELDS,
    ArchivedReadSerializer,
    ArticleReadSerializer,
    PublishedReadSerializer,
)
from core.audit import record_write
from core.identity import AccessAuthentication, Identity
from core.schemas import ARTICLE_ID, INVALID_DATA, NOT_FOUND, UNAVAILABLE, ErrorSerializer

OPERATIONS = {"publish": "articles.publish", "archive": "articles.archive"}
ERRORS = {
    400: INVALID_DATA,
    401: OpenApiResponse(ErrorSerializer, description="Identidad válida requerida."),
    403: OpenApiResponse(ErrorSerializer, description="Operación editorial no autorizada."),
    404: NOT_FOUND,
    409: OpenApiResponse(ErrorSerializer),
    503: UNAVAILABLE,
}


@extend_schema_serializer(component_name="AccionEditorial")
class EditorialInput(serializers.Serializer):
    """El cuerpo se valida estrictamente en _editorial, no incluye campos."""


class EditorialInputSchema(OpenApiSerializerExtension):
    target_class = EditorialInput

    def map_serializer(self, auto_schema, direction):
        return {"type": "object", "additionalProperties": False, "properties": {}}


def policy_context(request, view):
    # El contexto solo adapta el nombre de operación esperado por315. El principal
    # es exactamente el verificado por AccessAuthentication, nunca uno del cuerpo.
    policy_view = SimpleNamespace(operation=OPERATIONS.get(view.action))
    principal = SimpleNamespace(user=request.user, parser_context={"view": policy_view})
    return principal, policy_view


class EditorialPermission(BasePermission):
    def has_permission(self, request, view):
        if not isinstance(request.user, Identity) or not request.user.is_authenticated:
            return False
        try:
            from articles.access import ArticlePermission, article_scope
            from core.permissions import OperationPermission
        except ImportError:
            return False  # 315 ausente: nunca usar la política provisional AllowAll.
        principal, policy_view = policy_context(request, view)
        return bool(
            issubclass(ArticlePermission, OperationPermission)
            and policy_view.operation
            and "soporte" in article_scope(principal, policy_view)
            and ArticlePermission().has_permission(principal, policy_view)
        )


class EditorialActions:
    def _editorial(self, request, target):
        if not isinstance(request.data, dict) or request.data or request.query_params:
            raise serializers.ValidationError("Envía un objeto vacío sin parámetros de consulta.")
        identifier = serializers.UUIDField().run_validation(self.kwargs["pk"])
        # Se llega aquí únicamente tras EditorialPermission; sin315 no se importa
        # ni se consulta la visibilidad provisional. El filtro canónico precede al lock.
        from articles.access import visible_articles

        principal, _ = policy_context(request, self)
        with transaction.atomic():
            article = get_object_or_404(
                visible_articles(principal, Article.objects.all()).select_for_update(),
                pk=identifier,
            )
            try:
                article = transition_article(article.pk, target)
            except ModelValidationError as error:
                sources = {source: name for name, source in ARTICLE_JSON_FIELDS.items()}
                fields = getattr(error, "message_dict", {})
                detail = {
                    sources.get(field, field): "Revisa este campo para la transición."
                    for field in fields
                    if field in sources
                }
                payload = {
                    "codigo": "conflicto_editorial",
                    "detalle": "El artículo no cumple las reglas editoriales.",
                }
                if detail:
                    payload["campos"] = detail
                return Response(payload, status=409)
            body = ArticleReadSerializer(article).data
            record_write(request, OPERATIONS[self.action], article.pk)
        return Response(body)

    @extend_schema(
        operation_id="publicarArticulo",
        parameters=[ARTICLE_ID],
        request=EditorialInput,
        responses={
            200: PublishedReadSerializer,
            409: OpenApiResponse(ErrorSerializer),
            **ERRORS,
        },
        extensions={"x-implementation-status": "implementada-acceso-denegado-sin-matriz"},
    )
    @action(
        detail=True,
        methods=["post"],
        url_path="publicar",
        authentication_classes=[AccessAuthentication],
        permission_classes=[EditorialPermission],
    )
    def publish(self, request, *args, **kwargs):
        return self._editorial(request, Article.Status.PUBLISHED)

    @extend_schema(
        operation_id="archivarArticulo",
        parameters=[ARTICLE_ID],
        request=EditorialInput,
        responses={200: ArchivedReadSerializer, **ERRORS},
        extensions={"x-implementation-status": "implementada-acceso-denegado-sin-matriz"},
    )
    @action(
        detail=True,
        methods=["post"],
        url_path="archivar",
        authentication_classes=[AccessAuthentication],
        permission_classes=[EditorialPermission],
    )
    def archive(self, request, *args, **kwargs):
        return self._editorial(request, Article.Status.ARCHIVED)
