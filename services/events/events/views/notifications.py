from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ..authentication import EventsJWTAuthentication
from ..models import EventNotification
from ..pagination import EventLimitOffsetPagination
from ..serializers import (
    ErrorSerializer,
    EventNotificationPageSerializer,
    EventNotificationReadSerializer,
    EventNotificationSerializer,
)


class EventNotificationListView(APIView):
    authentication_classes = [EventsJWTAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id="listEventNotifications",
        description="Lista solo las notificaciones cuyo recipient_ref coincide con el sub del JWT.",
        responses={
            200: OpenApiResponse(
                response=EventNotificationPageSerializer,
                description="Página de notificaciones del usuario, de la más reciente a la primera",
            ),
            401: OpenApiResponse(response=ErrorSerializer, description="JWT ausente o inválido"),
        },
    )
    def get(self, request):
        queryset = EventNotification.objects.filter(recipient_ref=request.auth["sub"]).order_by(
            "-created_at", "-id"
        )
        paginator = EventLimitOffsetPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(EventNotificationSerializer(page, many=True).data)


class EventNotificationDetailView(APIView):
    authentication_classes = [EventsJWTAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id="markEventNotificationRead",
        description=(
            "Marca como leída una notificación propia; las de otros usuarios devuelven 404."
        ),
        request=EventNotificationReadSerializer,
        responses={
            200: OpenApiResponse(
                response=EventNotificationSerializer, description="Notificación actualizada"
            ),
            401: OpenApiResponse(response=ErrorSerializer, description="JWT ausente o inválido"),
            404: OpenApiResponse(
                response=ErrorSerializer, description="Notificación no encontrada"
            ),
            422: OpenApiResponse(response=ErrorSerializer, description="Datos inválidos"),
        },
    )
    def patch(self, request, id):
        serializer = EventNotificationReadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        notification = get_object_or_404(
            EventNotification.objects.filter(recipient_ref=request.auth["sub"]),
            pk=id,
        )

        with transaction.atomic():
            if notification.read_at is None:
                notification.read_at = timezone.now()
                notification.save(update_fields=["read_at"])
        return Response(EventNotificationSerializer(notification).data, status=status.HTTP_200_OK)
