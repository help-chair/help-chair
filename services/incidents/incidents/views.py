from django.db import transaction
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import Incident, Status
from .priority import Priority
from .serializers import (
    IncidentCreateSerializer,
    IncidentHistorySerializer,
    IncidentSerializer,
)

FILTERS = [
    OpenApiParameter(
        "status", OpenApiTypes.STR, enum=Status.values, description="Filtra por estado."
    ),
    OpenApiParameter(
        "priority", OpenApiTypes.STR, enum=Priority.values, description="Filtra por prioridad."
    ),
    OpenApiParameter(
        "assigned_to", OpenApiTypes.STR, description="Filtra por ID del agente asignado."
    ),
]


@extend_schema_view(
    list=extend_schema(
        summary="Listar incidentes",
        description="Ordenados por prioridad (P1 primero) y luego del más reciente al más antiguo.",
        parameters=FILTERS,
    ),
    create=extend_schema(
        summary="Registrar un incidente",
        description="El incidente nace en estado «nuevo» y su prioridad se calcula con la "
        "matriz impacto × urgencia.",
    ),
    retrieve=extend_schema(summary="Ver un incidente"),
    partial_update=extend_schema(
        summary="Actualizar parcialmente un incidente",
        description="Sirve para asignar, cambiar impacto o urgencia (la prioridad se recalcula) "
        "o cambiar de estado siguiendo las transiciones permitidas.",
    ),
    history=extend_schema(
        summary="Ver historial de cambios de un incidente",
        description="Lista cronológica de todos los cambios realizados en el incidente: "
        "quién, qué campo, valor antes y valor nuevo.",
    ),
)
class IncidentViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Incidentes (ITIL v4 · Incident Management). v0: sin autenticación (llega en la Fase 3)."""

    serializer_class = IncidentSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_serializer_class(self):
        if self.action == "create":
            return IncidentCreateSerializer
        return super().get_serializer_class()

    def get_queryset(self):
        queryset = Incident.objects.all()
        for field in ("status", "priority", "assigned_to"):
            value = self.request.query_params.get(field)
            if value:
                queryset = queryset.filter(**{field: value})
        return queryset

    def create(self, request, *args, **kwargs):
        source_event_id = str(request.data.get("source_event_id") or "").strip()
        if source_event_id:
            existing = Incident.objects.filter(source_event_id=source_event_id).first()
            if existing:
                serializer = IncidentSerializer(existing, context=self.get_serializer_context())
                return Response(serializer.data, status=status.HTTP_200_OK)

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            serializer.save()
        headers = self.get_success_headers(serializer.data)
        return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)

    @action(detail=True, methods=["get"], url_path="history", url_name="history")
    def history(self, request, pk=None):
        """Devuelve la bitácora de cambios de un incidente."""
        incident = self.get_object()
        entries = incident.history_entries.all()
        serializer = IncidentHistorySerializer(entries, many=True)
        return Response(serializer.data)
