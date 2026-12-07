"""Encuesta de la regla 2: solo quien reportó el evento puede decir si la solución le sirvió."""

from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ..actors import get_actor_ref
from ..authentication import EventsJWTAuthentication, raw_bearer_token
from ..models import Event
from ..serializers import ErrorSerializer, EventReadSerializer, KbSurveyAnswerSerializer
from ..services.kb_response import answer_survey


class EventKbSurveyView(APIView):
    authentication_classes = [EventsJWTAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id="answerEventKbSurvey",
        description=(
            "Respuesta del usuario a la encuesta de la regla 2. resolved=true cierra el evento "
            "con KB_RESOLVED; resolved=false lo devuelve a la clasificación normal."
        ),
        request={"application/json": KbSurveyAnswerSerializer},
        responses={
            200: OpenApiResponse(
                response=EventReadSerializer,
                description="Encuesta registrada: el evento cerrado o de vuelta en clasificación",
            ),
            401: OpenApiResponse(response=ErrorSerializer, description="JWT ausente o inválido"),
            403: OpenApiResponse(
                response=ErrorSerializer, description="Solo quien reportó el evento responde"
            ),
            404: OpenApiResponse(response=ErrorSerializer, description="Evento no encontrado"),
            409: OpenApiResponse(
                response=ErrorSerializer, description="El evento no tiene una encuesta pendiente"
            ),
            422: OpenApiResponse(response=ErrorSerializer, description="Datos inválidos"),
        },
    )
    def post(self, request, id):
        event = get_object_or_404(Event, id=id)
        if not event.reporter_ref or event.reporter_ref != request.auth.get("sub"):
            raise PermissionDenied("Solo quien reportó el evento puede responder la encuesta.")
        serializer = KbSurveyAnswerSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        answer_survey(
            event,
            resolved=serializer.validated_data["resolved"],
            actor_ref=get_actor_ref(request),
            user_token=raw_bearer_token(request),
        )
        event = Event.objects.select_related("service", "source").get(pk=event.pk)
        return Response(EventReadSerializer(event).data)
