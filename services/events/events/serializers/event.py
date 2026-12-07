import json

from django.conf import settings
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from ..models import (
    BusinessService,
    Event,
    EventCategory,
    EventOrigin,
    EventSource,
    EventType,
    Impact,
    Priority,
    Urgency,
)
from ..models.choices import ClosureCode, Destination, EventState, RoutingStatus
from .common import nullable_text
from .knowledge import EventKbResponseSerializer

OCCURRENCE_COUNT_HELP = (
    "Llegadas acumuladas de este evento: la primera más cada repetición deduplicada. El número "
    "de eventos similares dentro de la ventana T (n_eventos_similares de las reglas 3 y 7) es "
    "interno del motor de reglas y no se expone."
)


def _routings(instance):
    """Envíos del evento, del más antiguo al más reciente. Usa el prefetch si existe."""
    return sorted(instance.routings.all(), key=lambda r: (r.created_at, r.pk))


class RoutingEntrySerializer(serializers.Serializer):
    """Envío del evento a otro servicio, del más antiguo al más reciente."""

    destination = serializers.ChoiceField(choices=Destination.choices)
    rule_code = serializers.CharField(max_length=20)
    status = serializers.ChoiceField(choices=RoutingStatus.choices)
    remote_id = serializers.CharField(max_length=64, allow_null=True)
    attempts = serializers.IntegerField(min_value=0)
    last_error = serializers.CharField(allow_null=True)
    sent_at = serializers.DateTimeField(allow_null=True)


def _routing_entry(r):
    return {
        "destination": r.destination,
        "rule_code": r.rule_code,
        "status": r.status,
        "remote_id": r.remote_id or None,
        "attempts": r.attempts,
        "last_error": r.last_error or None,
        "sent_at": r.sent_at.isoformat() if r.sent_at else None,
    }


class BusinessServiceSerializer(serializers.ModelSerializer):
    description = serializers.CharField(
        read_only=True, allow_null=True, allow_blank=True, required=False
    )
    owner_department_ref = serializers.CharField(
        read_only=True, allow_null=True, allow_blank=True, required=False
    )

    class Meta:
        model = BusinessService
        fields = [
            "id",
            "code",
            "name",
            "description",
            "importance",
            "owner_department_ref",
            "is_active",
            "created_at",
            "updated_at",
        ]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["description"] = nullable_text(instance.description)
        data["owner_department_ref"] = nullable_text(instance.owner_department_ref)
        return data


class EventCreateSerializer(serializers.Serializer):
    origin = serializers.ChoiceField(choices=EventOrigin.choices, required=True)
    title = serializers.CharField(min_length=1, max_length=200)
    message = serializers.CharField(min_length=1, max_length=settings.EVENT_MESSAGE_MAX_LENGTH)
    event_type = serializers.ChoiceField(choices=EventType.choices, required=False)
    category = serializers.ChoiceField(choices=EventCategory.choices, required=False)
    service_code = serializers.SlugRelatedField(
        slug_field="code",
        queryset=BusinessService.objects.filter(is_active=True),
        source="service",
        required=False,
        allow_null=True,
    )
    source_name = serializers.SlugRelatedField(
        slug_field="name",
        queryset=EventSource.objects.filter(is_active=True),
        source="source",
        required=False,
        allow_null=True,
        help_text=(
            "Nombre de una fuente activa de /sources. Una fuente con clave de API solo se acepta "
            "con su cabecera X-API-Key; con la cabecera puede omitirse."
        ),
    )
    impact = serializers.ChoiceField(choices=Impact.choices, required=False)
    urgency = serializers.ChoiceField(choices=Urgency.choices, required=False)
    action_required = serializers.BooleanField(default=True)
    payload = serializers.DictField(default=dict)
    occurred_at = serializers.DateTimeField(required=False)
    ingestion_key = serializers.CharField(max_length=100, min_length=1, required=False)

    def validate_payload(self, value):
        payload_size = len(json.dumps(value, ensure_ascii=False).encode("utf-8"))
        if payload_size > settings.EVENT_PAYLOAD_MAX_BYTES:
            raise serializers.ValidationError(
                f"No puede superar {settings.EVENT_PAYLOAD_MAX_BYTES} bytes."
            )
        return value


class EventReadSerializer(serializers.ModelSerializer):
    service_code = serializers.CharField(read_only=True, allow_null=True, required=False)
    source_name = serializers.CharField(read_only=True, allow_null=True, required=False)
    payload = serializers.DictField(read_only=True)
    impact = serializers.ChoiceField(
        choices=Impact.choices, read_only=True, allow_null=True, required=False
    )
    urgency = serializers.ChoiceField(
        choices=Urgency.choices, read_only=True, allow_null=True, required=False
    )
    priority = serializers.ChoiceField(
        choices=Priority.choices, read_only=True, allow_null=True, required=False
    )
    reporter_ref = serializers.CharField(read_only=True, allow_null=True, required=False)
    assigned_to_ref = serializers.CharField(read_only=True, allow_null=True, required=False)
    assigned_group_ref = serializers.CharField(read_only=True, allow_null=True, required=False)
    sla_policy_id = serializers.IntegerField(read_only=True, allow_null=True, required=False)
    response_due_at = serializers.DateTimeField(read_only=True, allow_null=True, required=False)
    resolution_due_at = serializers.DateTimeField(read_only=True, allow_null=True, required=False)
    resolved_at = serializers.DateTimeField(read_only=True, allow_null=True, required=False)
    closed_at = serializers.DateTimeField(read_only=True, allow_null=True, required=False)
    closure_code = serializers.ChoiceField(
        choices=ClosureCode.choices, read_only=True, allow_null=True, required=False
    )
    state_reason = serializers.CharField(read_only=True, allow_null=True, required=False)
    state = serializers.ChoiceField(choices=EventState.choices, read_only=True)
    fingerprint = serializers.CharField(min_length=64, max_length=64, read_only=True)
    occurrence_count = serializers.IntegerField(
        min_value=1, read_only=True, help_text=OCCURRENCE_COUNT_HELP
    )
    kb_response = EventKbResponseSerializer(read_only=True, required=False)

    class Meta:
        model = Event
        fields = [
            "id",
            "origin",
            "event_type",
            "category",
            "title",
            "message",
            "payload",
            "service_code",
            "source_name",
            "impact",
            "urgency",
            "priority",
            "state",
            "action_required",
            "fingerprint",
            "occurrence_count",
            "first_seen_at",
            "last_seen_at",
            "reporter_ref",
            "assigned_to_ref",
            "assigned_group_ref",
            "sla_policy_id",
            "response_due_at",
            "resolution_due_at",
            "resolved_at",
            "closed_at",
            "closure_code",
            "state_reason",
            "kb_response",
            "created_at",
            "updated_at",
        ]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["service_code"] = instance.service.code if instance.service else None
        data["source_name"] = instance.source.name if instance.source else None
        payload = dict(instance.payload or {})
        payload.pop("_ingestion_key", None)
        data["payload"] = payload
        data["impact"] = nullable_text(instance.impact)
        data["urgency"] = nullable_text(instance.urgency)
        data["priority"] = nullable_text(instance.priority)
        data["reporter_ref"] = nullable_text(instance.reporter_ref)
        data["assigned_to_ref"] = nullable_text(instance.assigned_to_ref)
        data["assigned_group_ref"] = nullable_text(instance.assigned_group_ref)
        data["closure_code"] = nullable_text(instance.closure_code)
        data["state_reason"] = nullable_text(instance.state_reason)
        if data.get("kb_response") is None:
            data.pop("kb_response", None)
        return data


class EventListItemSerializer(serializers.ModelSerializer):
    service_code = serializers.CharField(read_only=True, allow_null=True, required=False)
    destination = serializers.ChoiceField(
        choices=[*Destination.values, None],
        read_only=True,
        allow_null=True,
        required=False,
    )
    assigned_to_ref = serializers.CharField(read_only=True, allow_null=True, required=False)
    priority = serializers.ChoiceField(
        choices=Priority.choices, read_only=True, allow_null=True, required=False
    )
    occurrence_count = serializers.IntegerField(
        min_value=1, read_only=True, help_text=OCCURRENCE_COUNT_HELP
    )

    class Meta:
        model = Event
        fields = [
            "id",
            "origin",
            "event_type",
            "category",
            "title",
            "priority",
            "state",
            "service_code",
            "destination",
            "assigned_to_ref",
            "occurrence_count",
            "last_seen_at",
            "resolution_due_at",
            "created_at",
        ]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["service_code"] = instance.service.code if instance.service else None
        routings = _routings(instance)
        data["destination"] = routings[-1].destination if routings else None
        data["assigned_to_ref"] = nullable_text(instance.assigned_to_ref)
        data["priority"] = nullable_text(instance.priority)
        return data


class EventPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True, required=False)
    previous = serializers.URLField(allow_null=True, required=False)
    results = EventListItemSerializer(many=True)


class EventDetailSerializer(EventReadSerializer):
    service = BusinessServiceSerializer(required=False)
    routing = serializers.SerializerMethodField()

    class Meta(EventReadSerializer.Meta):
        fields = [*EventReadSerializer.Meta.fields, "service", "routing"]

    @extend_schema_field(RoutingEntrySerializer(many=True))
    def get_routing(self, instance):
        return [_routing_entry(r) for r in _routings(instance)]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if instance.service is None:
            data.pop("service", None)
        return data
