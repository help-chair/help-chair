from django.db import IntegrityError, transaction
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from .authentication import actor_id, can_attend, current_company, jwt_enabled
from .models import Escalation, EscalationError, Incident, Status
from .priority import Priority
from .serializers import (
    EscalateSerializer,
    EscalationSerializer,
    IncidentCreateSerializer,
    IncidentHistorySerializer,
    IncidentSerializer,
    SatisfactionSurveySerializer,
)
from .sla import SlaState

# Una encuesta solo se responde cuando el servicio ya se restableció.
SURVEY_STATUSES = frozenset({Status.RESOLVED, Status.CLOSED})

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
    OpenApiParameter(
        "reported_by", OpenApiTypes.STR, description="Filtra por ID de quien reportó."
    ),
    OpenApiParameter(
        "affected_service", OpenApiTypes.STR, description="Filtra por servicio afectado."
    ),
    OpenApiParameter(
        "support_level", OpenApiTypes.INT, enum=[1, 2, 3], description="Filtra por nivel."
    ),
    OpenApiParameter(
        "sla_status",
        OpenApiTypes.STR,
        enum=[SlaState.BREACHED.value],
        description="`vencido`: solo incidentes abiertos con el SLA vencido.",
    ),
]

TEXT_FILTERS = ("status", "priority", "assigned_to", "reported_by", "affected_service")


@extend_schema_view(
    list=extend_schema(
        summary="Listar incidentes",
        description="Ordenados por prioridad (P1 primero) y luego del más reciente al más "
        "antiguo. Sin el permiso `tickets:atender` solo aparecen los propios.",
        parameters=FILTERS,
    ),
    create=extend_schema(
        summary="Registrar un incidente",
        description="El incidente nace en estado «nuevo», su prioridad se calcula con la "
        "matriz impacto × urgencia y su fecha objetivo con el SLA de la prioridad. Si ya existe "
        "uno con el mismo `source_event_id` (reintento de Eventos), responde 200 con ese.",
        request=IncidentCreateSerializer,
        responses={201: IncidentSerializer, 200: IncidentSerializer},
    ),
    retrieve=extend_schema(summary="Ver un incidente"),
    partial_update=extend_schema(
        summary="Actualizar parcialmente un incidente",
        description="Sirve para asignar, cambiar impacto o urgencia (la prioridad y el SLA se "
        "recalculan) o cambiar de estado siguiendo las transiciones permitidas. Rechazar, "
        "cancelar o reabrir exige `status_reason`. Pasar a `en_espera` pausa el SLA.",
    ),
    history=extend_schema(
        summary="Ver historial de cambios de un incidente",
        description="Lista de todos los cambios realizados en el incidente, del más reciente "
        "al más antiguo: quién, qué campo, valor anterior y valor nuevo.",
        responses={200: IncidentHistorySerializer(many=True)},
    ),
)
class IncidentViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Incidentes (ITIL v4 · Incident Management). Requiere el JWT de Accesos."""

    serializer_class = IncidentSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_serializer_class(self):
        if self.action == "create":
            return IncidentCreateSerializer
        return super().get_serializer_class()

    def get_queryset(self):
        queryset = Incident.objects.select_related("survey").filter(
            company_id=current_company(self.request)
        )
        if jwt_enabled() and not can_attend(self.request):
            queryset = queryset.filter(reported_by=actor_id(self.request))
        if self.action != "list":
            return queryset
        params = self.request.query_params
        for field in TEXT_FILTERS:
            if value := params.get(field):
                queryset = queryset.filter(**{field: value})
        if level := params.get("support_level"):
            if level not in {"1", "2", "3"}:
                raise ValidationError({"support_level": "Debe ser 1, 2 o 3."})
            queryset = queryset.filter(support_level=int(level))
        if params.get("sla_status") == SlaState.BREACHED:
            from django.utils import timezone

            queryset = queryset.filter(
                sla_due_at__lte=timezone.now(), sla_paused_at__isnull=True
            ).exclude(
                status__in=[Status.RESOLVED, Status.CLOSED, Status.REJECTED, Status.CANCELLED]
            )
        return queryset

    def create(self, request, *args, **kwargs):
        source_event_id = str(request.data.get("source_event_id") or "").strip()
        if source_event_id:
            existing = Incident.objects.filter(
                source_event_id=source_event_id, company_id=current_company(request)
            ).first()
            if existing:
                serializer = IncidentSerializer(existing, context=self.get_serializer_context())
                return Response(serializer.data, status=status.HTTP_200_OK)

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            incident = serializer.save()
        data = IncidentSerializer(incident, context=self.get_serializer_context()).data
        headers = self.get_success_headers(data)
        return Response(data, status=status.HTTP_201_CREATED, headers=headers)

    @action(detail=True, methods=["get"], url_path="history", url_name="history")
    def history(self, request, pk=None):
        """Devuelve la bitácora de cambios de un incidente."""
        incident = self.get_object()
        entries = incident.history_entries.all()
        serializer = IncidentHistorySerializer(entries, many=True)
        return Response(serializer.data)

    @extend_schema(
        summary="Escalar un incidente",
        description="Escalamiento manual: sube el incidente al siguiente nivel de soporte "
        "(1 → 2 → 3), mueve el grupo a `nivel-N` y registra el escalamiento como pendiente de "
        "llamada. Responde 400 si ya está en el nivel 3 o si está resuelto o en un estado final. "
        "Requiere `tickets:escalar`.",
        request=EscalateSerializer,
        responses={201: EscalationSerializer},
    )
    @action(detail=True, methods=["post"])
    def escalate(self, request, pk=None):
        incident = self.get_object()
        data = EscalateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        escalated_by = actor_id(request) or data.validated_data.get("escalated_by") or "sistema"
        try:
            escalation = incident.escalate(data.validated_data["reason"], escalated_by)
        except EscalationError as error:
            raise ValidationError({"detail": str(error)}) from error
        return Response(EscalationSerializer(escalation).data, status=status.HTTP_201_CREATED)

    @extend_schema(
        summary="Responder la encuesta de satisfacción",
        description="Quien reportó el incidente califica la atención (1–5) cuando ya está "
        "resuelto o cerrado. Solo se responde una vez; si estaba resuelto, el incidente se "
        "cierra (el reportante confirma que el servicio quedó restablecido).",
        request=SatisfactionSurveySerializer,
        responses={201: SatisfactionSurveySerializer},
    )
    @action(detail=True, methods=["post"])
    def survey(self, request, pk=None):
        incident = self.get_object()
        actor = actor_id(request)
        if jwt_enabled() and actor != incident.reported_by:
            raise PermissionDenied("Solo quien reportó el incidente responde la encuesta.")
        if incident.status not in SURVEY_STATUSES:
            raise ValidationError(
                {"detail": "La encuesta se responde cuando el incidente ya está resuelto."}
            )
        serializer = SatisfactionSurveySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                survey = serializer.save(
                    incident=incident, submitted_by=actor or incident.reported_by
                )
                if incident.status == Status.RESOLVED:
                    incident.status = Status.CLOSED
                    incident._changed_by = actor or incident.reported_by
                    incident.save()
        except IntegrityError:
            raise ValidationError(
                {"detail": "La encuesta de este incidente ya se respondió."}
            ) from None
        return Response(SatisfactionSurveySerializer(survey).data, status=status.HTTP_201_CREATED)


@extend_schema_view(
    list=extend_schema(
        summary="Listar escalamientos",
        description="Del más reciente al más antiguo. Es la lista del panel «Escalamientos».",
        parameters=[
            OpenApiParameter(
                "pending",
                OpenApiTypes.BOOL,
                description="true = solo los que aún no se llaman; false = solo los ya llamados.",
            ),
            OpenApiParameter(
                "incident", OpenApiTypes.INT, description="Filtra por ID del incidente."
            ),
        ],
    ),
    retrieve=extend_schema(summary="Ver un escalamiento"),
)
class EscalationViewSet(viewsets.ReadOnlyModelViewSet):
    """Escalamientos de incidentes. Se crean con POST /incidents/{id}/escalate/ o por SLA."""

    serializer_class = EscalationSerializer

    def get_queryset(self):
        queryset = Escalation.objects.select_related("incident").filter(
            incident__company_id=current_company(self.request)
        )
        if jwt_enabled() and not can_attend(self.request):
            queryset = queryset.filter(incident__reported_by=actor_id(self.request))
        pending = self.request.query_params.get("pending")
        if pending in ("true", "false"):
            queryset = queryset.filter(called_at__isnull=pending == "true")
        incident = self.request.query_params.get("incident")
        if incident:
            if not incident.isdigit():
                raise ValidationError({"incident": "Debe ser el ID numérico del incidente."})
            queryset = queryset.filter(incident_id=int(incident))
        return queryset

    @extend_schema(
        summary="Marcar un escalamiento como llamado",
        description="Incidentes ya llamó a alguien de mayor cargo. Responde 400 si ya estaba "
        "marcado. Requiere `tickets:escalar`.",
        request=None,
        responses={200: EscalationSerializer},
    )
    @action(detail=True, methods=["post"], url_path="mark-called")
    def mark_called(self, request, pk=None):
        escalation = self.get_object()
        try:
            escalation.mark_called()
        except EscalationError as error:
            raise ValidationError({"detail": str(error)}) from error
        return Response(EscalationSerializer(escalation).data)
