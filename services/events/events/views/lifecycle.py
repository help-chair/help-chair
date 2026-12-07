from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from ..actors import get_actor_ref
from ..authentication import MethodScopedJWTMixin
from ..models import ActorType, Event, EventState
from ..outbox.messages import enqueue_state_changed
from ..pagination import EventLimitOffsetPagination
from ..serializers import (
    AllowedTransitionsSerializer,
    ErrorSerializer,
    EventHistoryEntrySerializer,
    EventHistoryPageSerializer,
    EventReadSerializer,
    EventTransitionSerializer,
)
from ..services import allowed_transitions, assign_event, transition_event
from ..services.assignment import create_assignment_notification, ensure_assignment_sla

NOT_FOUND = OpenApiResponse(response=ErrorSerializer, description="Evento no encontrado")


class EventTransitionsView(MethodScopedJWTMixin, APIView):
    jwt_methods = frozenset({"POST"})
    permission_methods = frozenset({"POST"})

    @extend_schema(
        operation_id="listAllowedTransitions",
        responses={
            200: OpenApiResponse(
                response=AllowedTransitionsSerializer,
                description="Estado actual del evento y los estados a los que puede pasar",
            ),
            404: NOT_FOUND,
        },
    )
    def get(self, request, id):
        event = get_object_or_404(Event, id=id)
        return Response({"state": event.state, "allowed": allowed_transitions(event)})

    @extend_schema(
        operation_id="transitionEvent",
        request={"application/json": EventTransitionSerializer},
        responses={
            200: OpenApiResponse(
                response=EventReadSerializer, description="Evento en su nuevo estado"
            ),
            401: OpenApiResponse(response=ErrorSerializer, description="JWT ausente o inválido"),
            403: OpenApiResponse(
                response=ErrorSerializer, description="Permiso tickets:atender requerido"
            ),
            404: NOT_FOUND,
            409: OpenApiResponse(response=ErrorSerializer, description="Transición no permitida"),
            422: OpenApiResponse(response=ErrorSerializer, description="Datos inválidos"),
        },
    )
    def post(self, request, id):
        with transaction.atomic():
            event = get_object_or_404(Event.objects.select_related("service", "source"), id=id)
            serializer = EventTransitionSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            data = serializer.validated_data
            actor_ref = get_actor_ref(request)
            from_state = event.state
            old_assignment = (event.assigned_to_ref, event.assigned_group_ref)
            if data["to_state"] == EventState.ASSIGNED:
                event = assign_event(
                    event,
                    assigned_to_ref=_clearable(data, "assigned_to_ref"),
                    assigned_group_ref=_clearable(data, "assigned_group_ref"),
                    actor_ref=actor_ref,
                    enqueue_message=False,
                )
                event = ensure_assignment_sla(event)
                assignment_changed = old_assignment != (
                    event.assigned_to_ref,
                    event.assigned_group_ref,
                )
                if from_state != EventState.ASSIGNED or assignment_changed:
                    create_assignment_notification(event)
            else:
                event = transition_event(
                    event,
                    data["to_state"],
                    actor_ref=actor_ref,
                    reason=data.get("reason", ""),
                    closure_code=data.get("closure_code", ""),
                    enqueue_message=False,
                )
            if from_state != event.state:
                enqueue_state_changed(
                    event,
                    from_state=from_state,
                    to_state=event.state,
                    actor_type=ActorType.USER,
                    actor_ref=actor_ref,
                    changed_at=timezone.now(),
                )
            event = Event.objects.select_related("service", "source").get(pk=event.pk)
        return Response(EventReadSerializer(event).data)


class EventHistoryView(APIView):
    @extend_schema(
        operation_id="listEventHistory",
        parameters=[
            OpenApiParameter("limit", {"type": "integer", "minimum": 1, "maximum": 200}),
            OpenApiParameter("offset", {"type": "integer", "minimum": 0}),
        ],
        responses={
            200: OpenApiResponse(
                response=EventHistoryPageSerializer,
                description="Página del historial del evento, del cambio más reciente al primero",
            ),
            404: NOT_FOUND,
        },
    )
    def get(self, request, id):
        event = get_object_or_404(Event, id=id)
        queryset = event.history.order_by("-changed_at", "-id")
        paginator = EventLimitOffsetPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(EventHistoryEntrySerializer(page, many=True).data)


def _clearable(data, key):
    if key not in data:
        return None
    return data[key] or ""
