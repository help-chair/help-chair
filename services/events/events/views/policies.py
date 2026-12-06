"""CRUD de las políticas de SLA y de recurrencia (configuración por empresa)."""

from django.db import IntegrityError, transaction
from django.db.models import F, ProtectedError
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from ..actors import get_actor_ref
from ..models import Priority, RecurrencePolicy, SlaPolicy
from ..serializers import ErrorSerializer
from ..serializers.policies import (
    RecurrencePolicyCreateSerializer,
    RecurrencePolicySerializer,
    RecurrencePolicyUpdateSerializer,
    SlaPolicyCreateSerializer,
    SlaPolicySerializer,
    SlaPolicyUpdateSerializer,
)
from .common import LOCATION_HEADER, created_location
from .configuration import ConfigurationAPIView, ConfigurationConflict

_ERRORS = {
    401: "JWT ausente o inválido",
    403: "Permiso insuficiente",
    404: "Política no encontrada",
    409: "Conflicto",
    422: "Datos inválidos",
}


def _err(*codes):
    return {
        code: OpenApiResponse(response=ErrorSerializer, description=_ERRORS[code]) for code in codes
    }


class DuplicateSlaPolicy(ConfigurationConflict):
    default_code = "duplicate_policy"
    default_detail = "Ya existe una política de SLA para ese servicio y esa prioridad."


class SlaPolicyInUse(ConfigurationConflict):
    default_code = "policy_in_use"
    default_detail = "La política ya se aplicó a eventos y no se puede eliminar; modifícala."


class DuplicateRecurrencePolicy(ConfigurationConflict):
    default_code = "duplicate_policy"
    default_detail = "Ya existe una política de recurrencia con ese alcance (puede estar inactiva)."


def _violates(error, prefix):
    cause = error.__cause__ or error
    name = getattr(getattr(cause, "diag", None), "constraint_name", None)
    return name.startswith(prefix) if name else prefix in str(cause)


# --- SLA --------------------------------------------------------------------------------
class SlaPolicyListCreateView(ConfigurationAPIView):
    @extend_schema(
        operation_id="listSlaPolicies",
        description="Políticas de SLA, sin paginación. `service_code=default` es la general.",
        parameters=[
            OpenApiParameter("service_code", str, description="Código del servicio o `default`."),
            OpenApiParameter("priority", str, enum=Priority.values),
        ],
        responses={
            200: OpenApiResponse(
                response=SlaPolicySerializer(many=True), description="Políticas de SLA"
            ),
            **_err(401, 422),
        },
    )
    def get(self, request):
        queryset = SlaPolicy.objects.select_related("service")
        code = request.query_params.get("service_code")
        if code is not None:
            queryset = (
                queryset.filter(service__isnull=True)
                if code == "default"
                else queryset.filter(service__code=code)
            )
        priority = request.query_params.get("priority")
        if priority is not None:
            if priority not in Priority.values:
                raise ValidationError({"priority": f'"{priority}" no es un valor válido.'})
            queryset = queryset.filter(priority=priority)
        queryset = queryset.order_by(F("service_id").asc(nulls_first=True), "priority")
        return Response(SlaPolicySerializer(queryset, many=True).data)

    @extend_schema(
        operation_id="createSlaPolicy",
        description=(
            "Única por (`service_code`, `priority`); con `service_code` nulo es la política "
            "general y es única por prioridad. Solo afecta a los eventos que se registren "
            "después."
        ),
        request={"application/json": SlaPolicyCreateSerializer},
        parameters=[LOCATION_HEADER],
        responses={
            201: OpenApiResponse(
                response=SlaPolicySerializer, description="Política de SLA creada"
            ),
            **_err(401, 403, 409, 422),
        },
    )
    def post(self, request):
        serializer = SlaPolicyCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if SlaPolicy.objects.filter(
            service=data.get("service"), priority=data["priority"]
        ).exists():
            raise DuplicateSlaPolicy()
        actor = get_actor_ref(request)
        try:
            with transaction.atomic():
                policy = serializer.save(created_by_ref=actor, updated_by_ref=actor)
        except IntegrityError as error:
            if _violates(error, "uq_sla_"):
                raise DuplicateSlaPolicy() from error
            raise
        return Response(
            SlaPolicySerializer(policy).data,
            status=status.HTTP_201_CREATED,
            headers={"Location": created_location(request, "sla-policy-detail", id=policy.pk)},
        )


class SlaPolicyDetailView(ConfigurationAPIView):
    @staticmethod
    def _get(id):
        return get_object_or_404(SlaPolicy.objects.select_related("service"), pk=id)

    @extend_schema(
        operation_id="getSlaPolicy",
        responses={
            200: OpenApiResponse(response=SlaPolicySerializer, description="Política de SLA"),
            **_err(401, 404),
        },
    )
    def get(self, request, id):
        return Response(SlaPolicySerializer(self._get(id)).data)

    @extend_schema(
        operation_id="updateSlaPolicy",
        description=(
            "Modifica los tiempos. El servicio y la prioridad no cambian (`422`). Los eventos "
            "ya registrados conservan sus fechas de vencimiento."
        ),
        request={"application/json": SlaPolicyUpdateSerializer},
        responses={
            200: OpenApiResponse(
                response=SlaPolicySerializer, description="Política de SLA actualizada"
            ),
            **_err(401, 403, 404, 422),
        },
    )
    def patch(self, request, id):
        policy = self._get(id)
        serializer = SlaPolicyUpdateSerializer(policy, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        policy = serializer.save(updated_by_ref=get_actor_ref(request))
        return Response(SlaPolicySerializer(policy).data)

    @extend_schema(
        operation_id="deleteSlaPolicy",
        description="Si algún evento ya la usa responde 409: en ese caso, modifícala.",
        responses={204: OpenApiResponse(description="Eliminada"), **_err(401, 403, 404, 409)},
    )
    def delete(self, request, id):
        policy = self._get(id)
        try:
            with transaction.atomic():
                policy.delete()
        except ProtectedError as error:
            raise SlaPolicyInUse() from error
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- Recurrencia ------------------------------------------------------------------------
class RecurrencePolicyListCreateView(ConfigurationAPIView):
    @extend_schema(
        operation_id="listRecurrencePolicies",
        description=(
            "Umbrales de recurrencia (N veces en T días) de las reglas 3 y 7, sin paginación."
        ),
        responses={
            200: OpenApiResponse(
                response=RecurrencePolicySerializer(many=True),
                description="Políticas de recurrencia",
            ),
            **_err(401),
        },
    )
    def get(self, request):
        queryset = RecurrencePolicy.objects.select_related("service").order_by("id")
        return Response(RecurrencePolicySerializer(queryset, many=True).data)

    @extend_schema(
        operation_id="createRecurrencePolicy",
        description=(
            "Un campo nulo significa «cualquiera»; la política activa más específica gana. "
            "`CREATE_PROBLEM` envía el patrón a Problemas al alcanzar N; `WATCH_ALERT` solo "
            "registra y alerta. El alcance es único (409). Solo afecta a los eventos nuevos."
        ),
        request={"application/json": RecurrencePolicyCreateSerializer},
        parameters=[LOCATION_HEADER],
        responses={
            201: OpenApiResponse(
                response=RecurrencePolicySerializer, description="Política de recurrencia creada"
            ),
            **_err(401, 403, 409, 422),
        },
    )
    def post(self, request):
        serializer = RecurrencePolicyCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if RecurrencePolicy.objects.filter(
            event_type=data["event_type"],
            category=data["category"],
            service=data.get("service"),
        ).exists():
            raise DuplicateRecurrencePolicy()
        actor = get_actor_ref(request)
        try:
            with transaction.atomic():
                policy = serializer.save(created_by_ref=actor, updated_by_ref=actor)
        except IntegrityError as error:
            if _violates(error, "uq_recurrence_scope"):
                raise DuplicateRecurrencePolicy() from error
            raise
        return Response(
            RecurrencePolicySerializer(policy).data,
            status=status.HTTP_201_CREATED,
            headers={
                "Location": created_location(request, "recurrence-policy-detail", id=policy.pk)
            },
        )


class RecurrencePolicyDetailView(ConfigurationAPIView):
    @staticmethod
    def _get(id):
        return get_object_or_404(RecurrencePolicy.objects.select_related("service"), pk=id)

    @extend_schema(
        operation_id="getRecurrencePolicy",
        responses={
            200: OpenApiResponse(
                response=RecurrencePolicySerializer, description="Política de recurrencia"
            ),
            **_err(401, 404),
        },
    )
    def get(self, request, id):
        return Response(RecurrencePolicySerializer(self._get(id)).data)

    @extend_schema(
        operation_id="updateRecurrencePolicy",
        description="El alcance no cambia (`422`). Los eventos ya registrados conservan su umbral.",
        request={"application/json": RecurrencePolicyUpdateSerializer},
        responses={
            200: OpenApiResponse(
                response=RecurrencePolicySerializer,
                description="Política de recurrencia actualizada",
            ),
            **_err(401, 403, 404, 422),
        },
    )
    def patch(self, request, id):
        policy = self._get(id)
        serializer = RecurrencePolicyUpdateSerializer(policy, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        policy = serializer.save(updated_by_ref=get_actor_ref(request))
        return Response(RecurrencePolicySerializer(policy).data)

    @extend_schema(
        operation_id="deleteRecurrencePolicy",
        responses={204: OpenApiResponse(description="Eliminada"), **_err(401, 403, 404)},
    )
    def delete(self, request, id):
        self._get(id).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
