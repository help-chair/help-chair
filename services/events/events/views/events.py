from django.db import transaction
from django.db.models import Q
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import APIException, AuthenticationFailed, ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from ..actors import get_actor_ref
from ..authentication import (
    MethodScopedJWTMixin,
    OptionalEventsJWTAuthentication,
    raw_bearer_token,
)
from ..models import (
    TERMINAL_STATES,
    Event,
    EventCategory,
    EventOrigin,
    EventState,
    EventType,
    Priority,
)
from ..pagination import EventLimitOffsetPagination
from ..serializers import (
    ErrorSerializer,
    EventCreateSerializer,
    EventDetailSerializer,
    EventListItemSerializer,
    EventPageSerializer,
    EventReadSerializer,
    EventUpdateSerializer,
)
from ..services import register_event, update_event
from ..services.sources import API_KEY_HEADER, source_for_api_key
from .common import LOCATION_HEADER, created_location

ALLOWED_ORDERING = (
    "created_at",
    "-created_at",
    "last_seen_at",
    "-last_seen_at",
    "priority",
    "-priority",
    "resolution_due_at",
    "-resolution_due_at",
)


class AmbiguousCredentials(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Usa el JWT o la clave de API, no ambos."
    default_code = "ambiguous_credentials"


def _api_key_source(request):
    """Fuente dueña de la cabecera X-API-Key, o None si la petición no la trae."""
    api_key = request.headers.get(API_KEY_HEADER)
    if api_key is None:
        return None
    if request.auth is not None:
        raise AmbiguousCredentials()
    source = source_for_api_key(api_key.strip())
    if source is None:
        raise AuthenticationFailed(
            "La clave de API no es válida o su fuente está inactiva.", code="invalid_api_key"
        )
    return source


def _check_event_source(data, key_source):
    """Asigna la fuente de la clave y evita que una fuente con clave se use sin ella."""
    named = data.get("source")
    if key_source is None:
        if named is not None and named.api_key_hash:
            raise ValidationError(
                {"source_name": "Esta fuente solo acepta eventos con su clave de API (X-API-Key)."}
            )
        return
    errors = {}
    if data["origin"] != EventOrigin.SYSTEM:
        errors["origin"] = "Con clave de API el origen debe ser SYSTEM."
    if named is not None and named.pk != key_source.pk:
        errors["source_name"] = "No coincide con la fuente de la clave de API."
    if errors:
        raise ValidationError(errors)
    data["source"] = key_source


class EventListCreateView(APIView):
    authentication_classes = [OptionalEventsJWTAuthentication]

    @extend_schema(
        operation_id="listEvents",
        responses={
            200: OpenApiResponse(
                response=EventPageSerializer, description="Página de eventos que cumplen el filtro"
            ),
            422: OpenApiResponse(response=ErrorSerializer, description="Datos inválidos"),
        },
        parameters=[
            OpenApiParameter("state", str, enum=[value for value, _ in EventState.choices]),
            OpenApiParameter("event_type", str, enum=[value for value, _ in EventType.choices]),
            OpenApiParameter("category", str, enum=[value for value, _ in EventCategory.choices]),
            OpenApiParameter("priority", str, enum=[value for value, _ in Priority.choices]),
            OpenApiParameter("origin", str, enum=[value for value, _ in EventOrigin.choices]),
            OpenApiParameter("service_code", str),
            OpenApiParameter("assigned_to_ref", str),
            OpenApiParameter("open", bool),
            OpenApiParameter("created_from", OpenApiTypes.DATETIME),
            OpenApiParameter("created_to", OpenApiTypes.DATETIME),
            OpenApiParameter("search", {"type": "string", "maxLength": 100}),
            OpenApiParameter("ordering", str, enum=ALLOWED_ORDERING),
            OpenApiParameter("limit", {"type": "integer", "minimum": 1, "maximum": 200}),
            OpenApiParameter("offset", {"type": "integer", "minimum": 0}),
        ],
    )
    def get(self, request):
        queryset = Event.objects.select_related("service").prefetch_related("routings")

        enum_filters = {
            "state": dict(EventState.choices),
            "event_type": dict(EventType.choices),
            "category": dict(EventCategory.choices),
            "priority": dict(Priority.choices),
            "origin": dict(EventOrigin.choices),
        }
        for param, valid_values in enum_filters.items():
            value = request.query_params.get(param)
            if value is not None:
                if value not in valid_values:
                    raise ValidationError({param: f'"{value}" no es un valor válido.'})
                queryset = queryset.filter(**{param: value})

        service_code = request.query_params.get("service_code")
        if service_code is not None:
            queryset = queryset.filter(service__code=service_code)

        assigned_to_ref = request.query_params.get("assigned_to_ref")
        if assigned_to_ref is not None:
            queryset = queryset.filter(assigned_to_ref=assigned_to_ref)

        open_filter = request.query_params.get("open")
        if open_filter is not None:
            if open_filter not in ("true", "false"):
                raise ValidationError({"open": '"open" debe ser "true" o "false".'})
            if open_filter == "true":
                queryset = queryset.exclude(state__in=TERMINAL_STATES)
            else:
                queryset = queryset.filter(state__in=TERMINAL_STATES)

        created_from = request.query_params.get("created_from")
        if created_from is not None:
            created_from = self._parse_datetime(created_from, "created_from")
            queryset = queryset.filter(created_at__gte=created_from)

        created_to = request.query_params.get("created_to")
        if created_to is not None:
            created_to = self._parse_datetime(created_to, "created_to")
            queryset = queryset.filter(created_at__lte=created_to)

        search = request.query_params.get("search")
        if search is not None:
            if len(search) > 100:
                raise ValidationError({"search": "Debe tener como máximo 100 caracteres."})
            queryset = queryset.filter(Q(title__icontains=search) | Q(message__icontains=search))

        limit = request.query_params.get("limit")
        if limit is not None:
            try:
                limit_value = int(limit)
            except (TypeError, ValueError):
                raise ValidationError({"limit": "Debe ser un entero."}) from None
            if not 1 <= limit_value <= 200:
                raise ValidationError({"limit": "Debe estar entre 1 y 200."})

        offset = request.query_params.get("offset")
        if offset is not None:
            try:
                offset_value = int(offset)
            except (TypeError, ValueError):
                raise ValidationError({"offset": "Debe ser un entero."}) from None
            if offset_value < 0:
                raise ValidationError({"offset": "Debe ser mayor o igual que cero."})

        ordering = request.query_params.get("ordering", "-created_at")
        if ordering not in ALLOWED_ORDERING:
            raise ValidationError({"ordering": "Valor de ordenación no válido."})

        paginator = EventLimitOffsetPagination()
        page = paginator.paginate_queryset(queryset.order_by(ordering), request, view=self)
        return paginator.get_paginated_response(EventListItemSerializer(page, many=True).data)

    @extend_schema(
        operation_id="registerEvent",
        description=(
            "Registra un evento nuevo o deduplica si ya existe uno abierto con la misma "
            "huella (`fingerprint`) o `ingestion_key`. Si aplica la regla 1 (evento de "
            "sistema, informativo y sin acción requerida), el evento se cierra "
            "automáticamente pasando a estado `CLOSED`.\n\n"
            "Ingesta por webhook: un sistema registrado en `/sources` (tipo `WEBHOOK` o "
            "`SERVICE`) envía su clave en la cabecera `X-API-Key`. El evento queda con esa "
            "fuente, debe tener `origin=SYSTEM` y, si trae `source_name`, debe coincidir. Una "
            "fuente con clave no se acepta por `source_name` sin su clave. No se combinan JWT y "
            "clave en la misma petición. Sin la cabecera, el registro funciona como antes."
        ),
        request={"application/json": EventCreateSerializer},
        parameters=[LOCATION_HEADER],
        responses={
            201: OpenApiResponse(response=EventReadSerializer, description="Evento registrado"),
            200: OpenApiResponse(
                response=EventReadSerializer,
                description=(
                    "Evento deduplicado: se devuelve el evento abierto con la misma huella o "
                    "`ingestion_key`, con su contador de ocurrencias actualizado"
                ),
            ),
            401: OpenApiResponse(
                response=ErrorSerializer,
                description=(
                    "JWT inválido, clave de API inválida o de una fuente inactiva, o JWT y clave "
                    "en la misma petición"
                ),
            ),
            422: OpenApiResponse(response=ErrorSerializer, description="Datos inválidos"),
        },
    )
    def post(self, request):
        key_source = _api_key_source(request)
        serializer = EventCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        _check_event_source(serializer.validated_data, key_source)

        token = request.auth
        reporter_ref = None
        kb_token = None
        if token is not None and "tickets:atender" not in token.get("permisos", []):
            reporter_ref = token["sub"]
            kb_token = raw_bearer_token(request)
        actor_ref = f"source:{key_source.pk}" if key_source is not None else get_actor_ref(request)
        event, created = register_event(
            serializer.validated_data,
            actor_ref=actor_ref,
            reporter_ref=reporter_ref,
            kb_token=kb_token,
        )
        data = EventReadSerializer(event).data
        if created:
            return Response(
                data,
                status=status.HTTP_201_CREATED,
                headers={"Location": created_location(request, "event-detail", id=event.id)},
            )
        return Response(data, status=status.HTTP_200_OK)

    @staticmethod
    def _parse_datetime(value, field_name):
        try:
            return serializers.DateTimeField().to_internal_value(value)
        except serializers.ValidationError:
            raise ValidationError({field_name: "Debe ser una fecha ISO 8601 válida."}) from None


class EventDetailView(MethodScopedJWTMixin, APIView):
    jwt_methods = frozenset({"PATCH"})
    permission_methods = frozenset({"PATCH"})

    @extend_schema(
        operation_id="getEvent",
        responses={
            200: OpenApiResponse(
                response=EventDetailSerializer,
                description="Detalle del evento con su servicio y sus envíos a otros servicios",
            ),
            404: OpenApiResponse(response=ErrorSerializer, description="Evento no encontrado"),
        },
    )
    def get(self, request, id):
        event = get_object_or_404(
            Event.objects.select_related("service", "source").prefetch_related("routings"),
            id=id,
        )
        return Response(EventDetailSerializer(event).data)

    @extend_schema(
        operation_id="updateEvent",
        description=(
            "Actualiza campos de gestión del evento (`assigned_to_ref`, "
            "`assigned_group_ref`, `impact`, `urgency`, `category` y `note`). Si se asigna "
            "un usuario o grupo desde un evento en estado `NEW` o `REOPENED`, el evento "
            "pasa automáticamente a `ASSIGNED`."
        ),
        request={"application/json": EventUpdateSerializer},
        responses={
            200: OpenApiResponse(response=EventReadSerializer, description="Evento actualizado"),
            401: OpenApiResponse(response=ErrorSerializer, description="JWT ausente o inválido"),
            403: OpenApiResponse(
                response=ErrorSerializer, description="Permiso tickets:atender requerido"
            ),
            404: OpenApiResponse(response=ErrorSerializer, description="Evento no encontrado"),
            409: OpenApiResponse(response=ErrorSerializer, description="Conflicto de estado"),
            422: OpenApiResponse(response=ErrorSerializer, description="Datos inválidos"),
        },
    )
    def patch(self, request, id):
        with transaction.atomic():
            event = get_object_or_404(Event.objects.select_related("service", "source"), id=id)
            serializer = EventUpdateSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            event = update_event(event, serializer.validated_data, actor_ref=get_actor_ref(request))
            event = Event.objects.select_related("service", "source").get(pk=event.pk)
        return Response(EventReadSerializer(event).data)
