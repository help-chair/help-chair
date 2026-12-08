from rest_framework import serializers

from incidents.messaging.service import create_incident

from .authentication import actor_id, can_attend, current_company
from .models import (
    LEVEL_GROUP,
    NOT_ESCALABLE,
    REASON_REQUIRED,
    Escalation,
    Incident,
    IncidentHistory,
    SatisfactionSurvey,
    Status,
)
from .sla import ResponseState, SlaState

INCIDENT_FIELDS = [
    "id",
    "code",
    "company_id",
    "title",
    "description",
    "impact",
    "urgency",
    "priority",
    "status",
    "status_reason",
    "resolution_notes",
    "support_level",
    "affected_service",
    "reported_by",
    "reporter_email",
    "assigned_to",
    "assignment_group",
    "source_event_id",
    "problem_id",
    "response_due_at",
    "responded_at",
    "response_status",
    "sla_due_at",
    "sla_status",
    "sla_source",
    "sla_paused_at",
    "sla_breached_at",
    "survey",
    "created_at",
    "updated_at",
    "resolved_at",
    "closed_at",
]

READ_ONLY_FIELDS = [
    "company_id",
    "priority",
    "support_level",
    "response_due_at",
    "responded_at",
    "sla_due_at",
    "sla_source",
    "sla_paused_at",
    "sla_breached_at",
    "created_at",
    "updated_at",
    "resolved_at",
    "closed_at",
]

STATUS_HELP = (
    "Estado ITIL. Al crear siempre es «nuevo»; después solo puede cambiar siguiendo las "
    "transiciones permitidas. Rechazar, cancelar o reabrir exige `status_reason`."
)


class SatisfactionSurveySerializer(serializers.ModelSerializer):
    rating = serializers.IntegerField(
        min_value=1, max_value=5, help_text="Calificación de 1 (mal) a 5 (excelente)."
    )

    class Meta:
        model = SatisfactionSurvey
        fields = ["rating", "comment", "submitted_by", "created_at"]
        read_only_fields = ["submitted_by", "created_at"]


class _IncidentBaseSerializer(serializers.ModelSerializer):
    code = serializers.CharField(
        read_only=True, help_text="Identificador legible del incidente, p. ej. INC-000042."
    )
    sla_status = serializers.ChoiceField(
        choices=SlaState.choices,
        read_only=True,
        help_text="Estado del SLA ahora: en tiempo, por vencer, vencido, pausado, cumplido…",
    )
    response_status = serializers.ChoiceField(
        choices=ResponseState.choices,
        read_only=True,
        help_text="SLA de atención: pendiente, vencida, cumplida o incumplida.",
    )
    survey = SatisfactionSurveySerializer(read_only=True, allow_null=True)

    class Meta:
        model = Incident
        fields = INCIDENT_FIELDS
        read_only_fields = READ_ONLY_FIELDS
        extra_kwargs = {"status": {"help_text": STATUS_HELP}}

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if "survey" in data and not hasattr(instance, "survey"):
            data["survey"] = None
        return data


class IncidentCreateSerializer(_IncidentBaseSerializer):
    """Alta de un incidente. Nace en «nuevo» y su prioridad sale de la matriz."""

    class Meta(_IncidentBaseSerializer.Meta):
        extra_kwargs = {
            "status": {"help_text": STATUS_HELP},
            "reported_by": {
                "required": False,
                "help_text": "ID del usuario que reporta (Accesos). Con JWT, si quien registra no "
                "atiende tickets, siempre es él mismo.",
            },
        }

    def validate(self, attrs):
        request = self.context.get("request")
        # Un incidente siempre nace en estado Nuevo.
        if attrs.get("status") not in (None, Status.NEW):
            raise serializers.ValidationError(
                {"status": "Un incidente nuevo siempre empieza en estado «nuevo»."}
            )
        if request is not None:
            actor = actor_id(request)
            if actor and (not can_attend(request) or not attrs.get("reported_by")):
                # El usuario final solo reporta a su nombre.
                attrs["reported_by"] = actor
        if not attrs.get("reported_by"):
            raise serializers.ValidationError({"reported_by": "Este campo es requerido."})
        return attrs

    def create(self, validated_data):
        request = self.context.get("request")
        if request is not None:
            # La empresa sale del token (o del stack), nunca del cuerpo de la petición.
            validated_data["company_id"] = current_company(request)
        incident, _duplicate = create_incident(validated_data)
        return incident


class IncidentSerializer(_IncidentBaseSerializer):
    """Lectura y actualización parcial. `changed_by` queda en el historial."""

    changed_by = serializers.CharField(
        write_only=True,
        required=False,
        help_text="ID del usuario (Accesos) que realiza el cambio. Con JWT se toma del token.",
    )

    class Meta(_IncidentBaseSerializer.Meta):
        fields = [*INCIDENT_FIELDS, "changed_by"]

    def validate(self, attrs):
        new_status = attrs.get("status")
        if self.instance is None:
            if new_status not in (None, Status.NEW):
                raise serializers.ValidationError(
                    {"status": "Un incidente nuevo siempre empieza en estado «nuevo»."}
                )
            return attrs

        if new_status and new_status != self.instance.status:
            if not self.instance.can_transition_to(new_status):
                raise serializers.ValidationError(
                    {"status": f"No se puede pasar de «{self.instance.status}» a «{new_status}»."}
                )
            assigned_to = attrs.get("assigned_to", self.instance.assigned_to)
            if new_status == Status.ASSIGNED and not assigned_to:
                raise serializers.ValidationError(
                    {"assigned_to": "Para pasar a «asignado» hace falta un agente."}
                )
            if new_status in REASON_REQUIRED and not (attrs.get("status_reason") or "").strip():
                raise serializers.ValidationError(
                    {"status_reason": f"Explica el motivo para pasar a «{new_status}»."}
                )

        group = attrs.get("assignment_group")
        if group is not None and (match := LEVEL_GROUP.match(group)):
            if int(match.group(1)) < self.instance.support_level:
                raise serializers.ValidationError(
                    {"assignment_group": "Un incidente no baja de nivel de soporte."}
                )
            if (
                int(match.group(1)) > self.instance.support_level
                and self.instance.status in NOT_ESCALABLE
            ):
                raise serializers.ValidationError(
                    {"assignment_group": "Un incidente resuelto o cerrado ya no se escala."}
                )
        return attrs

    def update(self, instance, validated_data):
        request = self.context.get("request")
        changed_by = validated_data.pop("changed_by", None)
        actor = actor_id(request) if request is not None else ""
        instance._changed_by = actor or changed_by or None
        previous_level = instance.support_level
        instance = super().update(instance, validated_data)
        # Escalar desde el frontend (grupo `nivel-N`) también deja registro del escalamiento.
        if instance.support_level > previous_level:
            for level in range(previous_level + 1, instance.support_level + 1):
                Escalation.objects.create(
                    incident=instance,
                    level=level,
                    reason=f"Reasignado al grupo {instance.assignment_group}.",
                    escalated_by=(instance._changed_by or "sistema")[:64],
                )
        return instance


class IncidentHistorySerializer(serializers.ModelSerializer):
    class Meta:
        model = IncidentHistory
        fields = [
            "id",
            "incident",
            "changed_by",
            "field_name",
            "old_value",
            "new_value",
            "changed_at",
        ]
        read_only_fields = fields


class EscalateSerializer(serializers.Serializer):
    reason = serializers.CharField(
        max_length=2000, help_text="Por qué el nivel actual no puede resolverlo."
    )
    escalated_by = serializers.CharField(
        max_length=64,
        required=False,
        help_text="ID de quien escala (Accesos). Con JWT se toma del token.",
    )


class EscalationSerializer(serializers.ModelSerializer):
    incident_code = serializers.CharField(source="incident.code", read_only=True)

    class Meta:
        model = Escalation
        fields = [
            "id",
            "incident",
            "incident_code",
            "level",
            "reason",
            "escalated_by",
            "automatic",
            "escalated_at",
            "called_at",
        ]
        read_only_fields = fields
