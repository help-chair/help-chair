"""Serializers de las fuentes de eventos (/sources) y de la respuesta que trae la clave de API."""

from rest_framework import serializers

from ..models import EventSource
from ..models.choices import SourceKind

KIND_IMMUTABLE = "El tipo de la fuente no se puede modificar."


class EventSourceSerializer(serializers.ModelSerializer):
    """Fuente registrada. La clave de API nunca se devuelve en las lecturas."""

    class Meta:
        model = EventSource
        fields = ["id", "name", "kind", "is_active", "created_at", "updated_at"]
        read_only_fields = fields


class EventSourceCreateSerializer(serializers.ModelSerializer):
    name = serializers.CharField(min_length=1, max_length=100)
    kind = serializers.ChoiceField(
        choices=SourceKind.choices,
        help_text="WEBHOOK y SERVICE reciben una clave de API; USER_FORM e INTERNAL no.",
    )
    is_active = serializers.BooleanField(default=True)

    class Meta:
        model = EventSource
        fields = ["name", "kind", "is_active"]


class EventSourceUpdateSerializer(serializers.ModelSerializer):
    name = serializers.CharField(min_length=1, max_length=100, required=False)
    is_active = serializers.BooleanField(
        required=False,
        help_text="false bloquea la clave de API de la fuente hasta reactivarla.",
    )

    class Meta:
        model = EventSource
        fields = ["name", "is_active"]

    def validate(self, attrs):
        if "kind" in (getattr(self, "initial_data", None) or {}):
            raise serializers.ValidationError({"kind": KIND_IMMUTABLE})
        if not attrs:
            raise serializers.ValidationError("Envía al menos un campo.")
        return attrs


class EventSourceWithKeySerializer(EventSourceSerializer):
    """Fuente recién creada o con su clave rotada: única respuesta que trae la clave."""

    api_key = serializers.CharField(
        allow_null=True,
        read_only=True,
        help_text=(
            "Clave de API en claro; se muestra solo en esta respuesta y no se puede recuperar "
            "después. Se envía en la cabecera X-API-Key de POST /events. null en las fuentes "
            "USER_FORM e INTERNAL."
        ),
    )

    class Meta(EventSourceSerializer.Meta):
        fields = [*EventSourceSerializer.Meta.fields, "api_key"]
        read_only_fields = fields

    def __init__(self, *args, api_key=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._api_key = api_key

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["api_key"] = self._api_key
        return data
