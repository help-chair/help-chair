"""CRUD de las fuentes de eventos y rotación de su clave de API (configuración por empresa).

Lectura con JWT de cualquier rol; escritura con el permiso empresa:configurar. La clave de las
fuentes WEBHOOK y SERVICE se entrega solo al crear la fuente y al rotarla. Una fuente con
eventos no se elimina (409): se desactiva con PATCH is_active=false.
"""

from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from ..actors import get_actor_ref
from ..models import Event, EventSource
from ..serializers import ErrorSerializer
from ..serializers.sources import (
    EventSourceCreateSerializer,
    EventSourceSerializer,
    EventSourceUpdateSerializer,
    EventSourceWithKeySerializer,
)
from ..services.sources import issue_api_key, uses_api_key
from .common import LOCATION_HEADER, created_location
from .configuration import ConfigurationAPIView, ConfigurationConflict

_ERRORS = {
    401: "JWT ausente o inválido",
    403: "Permiso insuficiente",
    404: "Fuente no encontrada",
    422: "Datos inválidos",
}


def _err(*codes, conflict=None):
    responses = {
        code: OpenApiResponse(response=ErrorSerializer, description=_ERRORS[code]) for code in codes
    }
    if conflict:
        responses[409] = OpenApiResponse(response=ErrorSerializer, description=conflict)
    return responses


class DuplicateSourceName(ConfigurationConflict):
    default_code = "duplicate_name"
    default_detail = "Ya existe una fuente con ese nombre."


class SourceInUse(ConfigurationConflict):
    default_code = "source_in_use"
    default_detail = "La fuente tiene eventos y no se puede eliminar; desactívala."


class SourceWithoutApiKey(ConfigurationConflict):
    default_code = "source_without_api_key"
    default_detail = "Las fuentes USER_FORM e INTERNAL no usan clave de API."


def _is_duplicate_name(error):
    cause = error.__cause__ or error
    name = getattr(getattr(cause, "diag", None), "constraint_name", None)
    if name:
        return name == "event_source_name_key"
    return "event_source.name" in str(cause)


def _get(id, *, lock=False):
    queryset = EventSource.objects.select_for_update() if lock else EventSource.objects
    return get_object_or_404(queryset, pk=id)


class EventSourceListCreateView(ConfigurationAPIView):
    @extend_schema(
        operation_id="listEventSources",
        description="Fuentes de eventos registradas, ordenadas por nombre y sin paginación.",
        responses={
            200: OpenApiResponse(
                response=EventSourceSerializer(many=True), description="Fuentes de eventos"
            ),
            **_err(401),
        },
    )
    def get(self, request):
        queryset = EventSource.objects.order_by("name", "id")
        return Response(EventSourceSerializer(queryset, many=True).data)

    @extend_schema(
        operation_id="createEventSource",
        description=(
            "Registra una fuente. Las de tipo `WEBHOOK` y `SERVICE` reciben una clave de API "
            "que se muestra **solo en esta respuesta** (`api_key`); las demás la traen en null. "
            "El nombre es único (409)."
        ),
        request={"application/json": EventSourceCreateSerializer},
        parameters=[LOCATION_HEADER],
        responses={
            201: OpenApiResponse(
                response=EventSourceWithKeySerializer,
                description="Fuente creada, con su clave de API si su tipo la usa",
            ),
            **_err(401, 403, 422, conflict="Nombre duplicado"),
        },
    )
    def post(self, request):
        serializer = EventSourceCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if EventSource.objects.filter(name=data["name"]).exists():
            raise DuplicateSourceName()
        actor = get_actor_ref(request)
        source = EventSource(**data, created_by_ref=actor, updated_by_ref=actor)
        api_key = issue_api_key(source) if uses_api_key(source.kind) else None
        try:
            with transaction.atomic():
                source.save()
        except IntegrityError as error:
            if _is_duplicate_name(error):
                raise DuplicateSourceName() from error
            raise
        return Response(
            EventSourceWithKeySerializer(source, api_key=api_key).data,
            status=status.HTTP_201_CREATED,
            headers={"Location": created_location(request, "source-detail", id=source.pk)},
        )


class EventSourceDetailView(ConfigurationAPIView):
    @extend_schema(
        operation_id="getEventSource",
        responses={
            200: OpenApiResponse(response=EventSourceSerializer, description="Fuente de eventos"),
            **_err(401, 404),
        },
    )
    def get(self, request, id):
        return Response(EventSourceSerializer(_get(id)).data)

    @extend_schema(
        operation_id="updateEventSource",
        description=(
            "Cambia el nombre o el estado. El tipo no cambia (`422`). Con `is_active=false` la "
            "fuente deja de aceptar eventos y su clave de API; al reactivarla vuelve a servir la "
            "misma clave (rótala si se filtró)."
        ),
        request={"application/json": EventSourceUpdateSerializer},
        responses={
            200: OpenApiResponse(response=EventSourceSerializer, description="Fuente actualizada"),
            **_err(401, 403, 404, 422, conflict="Nombre duplicado"),
        },
    )
    def patch(self, request, id):
        source = _get(id)
        serializer = EventSourceUpdateSerializer(source, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        name = serializer.validated_data.get("name")
        if name and EventSource.objects.filter(name=name).exclude(pk=source.pk).exists():
            raise DuplicateSourceName()
        try:
            with transaction.atomic():
                source = serializer.save(updated_by_ref=get_actor_ref(request))
        except IntegrityError as error:
            if _is_duplicate_name(error):
                raise DuplicateSourceName() from error
            raise
        return Response(EventSourceSerializer(source).data)

    @extend_schema(
        operation_id="deleteEventSource",
        description="Si la fuente tiene eventos responde 409: en ese caso, desactívala.",
        responses={
            204: OpenApiResponse(description="Fuente eliminada"),
            **_err(401, 403, 404, conflict="Fuente en uso"),
        },
    )
    def delete(self, request, id):
        try:
            with transaction.atomic():
                source = _get(id, lock=True)
                if Event.objects.filter(source_id=source.pk).exists():
                    raise SourceInUse()
                source.delete()
        except ProtectedError as error:
            raise SourceInUse() from error
        return Response(status=status.HTTP_204_NO_CONTENT)


class EventSourceRotateKeyView(ConfigurationAPIView):
    @extend_schema(
        operation_id="rotateEventSourceKey",
        description=(
            "Genera una clave de API nueva para una fuente `WEBHOOK` o `SERVICE`; la anterior "
            "deja de servir de inmediato. La clave nueva se muestra **solo en esta respuesta**. "
            "Las fuentes `USER_FORM` e `INTERNAL` responden 409."
        ),
        request=None,
        responses={
            200: OpenApiResponse(
                response=EventSourceWithKeySerializer, description="Fuente con su clave nueva"
            ),
            **_err(401, 403, 404, conflict="La fuente no usa clave de API"),
        },
    )
    def post(self, request, id):
        with transaction.atomic():
            source = _get(id, lock=True)
            if not uses_api_key(source.kind):
                raise SourceWithoutApiKey()
            api_key = issue_api_key(source)
            source.updated_by_ref = get_actor_ref(request)
            source.save(update_fields=["api_key_hash", "updated_by_ref", "updated_at"])
        return Response(EventSourceWithKeySerializer(source, api_key=api_key).data)
