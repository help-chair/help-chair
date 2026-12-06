"""Serializers de la regla 2: solución de la KB entregada al usuario y su encuesta."""

from rest_framework import serializers

from ..models import KbResponseStatus
from .common import nullable_text


class KbSolutionSerializer(serializers.Serializer):
    article_ref = serializers.CharField(read_only=True)
    title = serializers.CharField(source="article_title", read_only=True)
    content = serializers.CharField(source="solution", read_only=True)
    author_ref = serializers.CharField(read_only=True, allow_null=True)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["author_ref"] = nullable_text(instance.author_ref)
        return data


class KbSurveySerializer(serializers.Serializer):
    question = serializers.CharField(source="SURVEY_QUESTION", read_only=True)
    expires_at = serializers.DateTimeField(source="survey_expires_at", read_only=True)
    answered_at = serializers.DateTimeField(read_only=True, allow_null=True)
    resolved = serializers.BooleanField(read_only=True, allow_null=True)


class EventKbResponseSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=KbResponseStatus.choices, read_only=True)
    responded_at = serializers.DateTimeField(read_only=True)
    solution = KbSolutionSerializer(source="*", read_only=True)
    survey = KbSurveySerializer(source="*", read_only=True)
    usage_registered = serializers.BooleanField(read_only=True)


class KbSurveyAnswerSerializer(serializers.Serializer):
    resolved = serializers.BooleanField()
