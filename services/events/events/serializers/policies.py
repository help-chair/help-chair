"""Serializers de las políticas de SLA y de recurrencia."""

from django.conf import settings
from rest_framework import serializers

from ..models import (
    BusinessService,
    EventCategory,
    EventType,
    RecurrencePolicy,
    SlaPolicy,
)
from .common import nullable_text

IMMUTABLE = "No se puede cambiar; elimina la política y crea otra."


def _reject_immutable(serializer, names):
    sent = set(getattr(serializer, "initial_data", None) or {})
    errors = {name: IMMUTABLE for name in names if name in sent}
    if errors:
        raise serializers.ValidationError(errors)


def _require_one_field(attrs):
    if not attrs:
        raise serializers.ValidationError("Envía al menos un campo.")


def _check_retention(window_days):
    """La ventana no puede contar ocurrencias que la retención ya borró."""
    retention_days = settings.EVENT_OCCURRENCE_RETENTION_DAYS
    if retention_days and window_days > retention_days:
        raise serializers.ValidationError(
            {
                "window_days": (
                    f"No puede ser mayor que la retención de ocurrencias ({retention_days} días)."
                )
            }
        )


def _service_field():
    return serializers.SlugRelatedField(
        slug_field="code",
        queryset=BusinessService.objects.all(),
        source="service",
        required=False,
        allow_null=True,
    )


def _check_minutes(serializer, attrs):
    """La resolución no puede vencer antes que la respuesta (también en un PATCH parcial)."""
    current = serializer.instance
    response = attrs.get("response_minutes", getattr(current, "response_minutes", None))
    resolution = attrs.get("resolution_minutes", getattr(current, "resolution_minutes", None))
    if response is not None and resolution is not None and resolution < response:
        raise serializers.ValidationError(
            {"resolution_minutes": "Debe ser mayor o igual que response_minutes."}
        )


# --- SLA --------------------------------------------------------------------------------
class SlaPolicyCreateSerializer(serializers.ModelSerializer):
    service_code = _service_field()

    class Meta:
        model = SlaPolicy
        fields = [
            "service_code",
            "priority",
            "response_minutes",
            "resolution_minutes",
            "uses_business_hours",
        ]
        extra_kwargs = {
            "response_minutes": {"min_value": 1},
            "resolution_minutes": {"min_value": 1},
        }
        # La unicidad la decide la vista (409); sin esto DRF la devolvería como 422.
        validators = []

    def validate(self, attrs):
        _check_minutes(self, attrs)
        return attrs


class SlaPolicySerializer(SlaPolicyCreateSerializer):
    class Meta(SlaPolicyCreateSerializer.Meta):
        fields = ["id", *SlaPolicyCreateSerializer.Meta.fields, "created_at", "updated_at"]


class SlaPolicyUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = SlaPolicy
        fields = ["response_minutes", "resolution_minutes", "uses_business_hours"]
        extra_kwargs = {
            "response_minutes": {"min_value": 1, "required": False},
            "resolution_minutes": {"min_value": 1, "required": False},
            "uses_business_hours": {"required": False},
        }
        validators = []

    def validate(self, attrs):
        _reject_immutable(self, ("service_code", "priority"))
        _require_one_field(attrs)
        _check_minutes(self, attrs)
        return attrs


# --- Recurrencia (reglas 3 y 7) ---------------------------------------------------------
class RecurrencePolicyCreateSerializer(serializers.ModelSerializer):
    event_type = serializers.ChoiceField(choices=EventType.choices, required=False, allow_null=True)
    category = serializers.ChoiceField(
        choices=EventCategory.choices, required=False, allow_null=True
    )
    service_code = _service_field()

    class Meta:
        model = RecurrencePolicy
        fields = [
            "event_type",
            "category",
            "service_code",
            "threshold_count",
            "window_days",
            "action",
            "is_active",
        ]
        extra_kwargs = {
            "threshold_count": {"min_value": 1},
            "window_days": {"min_value": 1},
            "action": {"required": True},
        }
        validators = []

    def validate(self, attrs):
        # Nulo u omitido = "cualquiera"; en la BD es la cadena vacía.
        for name in ("event_type", "category"):
            if attrs.get(name) is None:
                attrs[name] = ""
        _check_retention(attrs["window_days"])
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["event_type"] = nullable_text(instance.event_type)
        data["category"] = nullable_text(instance.category)
        return data


class RecurrencePolicySerializer(RecurrencePolicyCreateSerializer):
    class Meta(RecurrencePolicyCreateSerializer.Meta):
        fields = [
            "id",
            *RecurrencePolicyCreateSerializer.Meta.fields,
            "created_at",
            "updated_at",
        ]


class RecurrencePolicyUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = RecurrencePolicy
        fields = ["threshold_count", "window_days", "action", "is_active"]
        extra_kwargs = {
            "threshold_count": {"min_value": 1, "required": False},
            "window_days": {"min_value": 1, "required": False},
            "action": {"required": False},
            "is_active": {"required": False},
        }
        validators = []

    def validate(self, attrs):
        _reject_immutable(self, ("event_type", "category", "service_code"))
        _require_one_field(attrs)
        if "window_days" in attrs or attrs.get("is_active"):
            _check_retention(attrs.get("window_days", self.instance.window_days))
        return attrs
