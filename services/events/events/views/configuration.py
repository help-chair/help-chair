from django.db import IntegrityError, transaction
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ..actors import get_actor_ref
from ..authentication import CanConfigureCompany, EventsJWTAuthentication
from ..models import (
    BusinessService,
    Event,
    Impact,
    PriorityMatrix,
    RecurrencePolicy,
    SlaPolicy,
    Urgency,
)
from ..pagination import EventLimitOffsetPagination
from ..priority_defaults import DEFAULT_MATRIX
from ..serializers import ErrorSerializer
from ..serializers.configuration import (
    BusinessServiceConfigCreateSerializer,
    BusinessServiceConfigPageSerializer,
    BusinessServiceConfigPatchSerializer,
    BusinessServiceConfigPutSerializer,
    BusinessServiceConfigSerializer,
    PriorityMatrixCellSerializer,
    PriorityMatrixCellUpdateSerializer,
    PriorityMatrixPageSerializer,
)
from .common import LOCATION_HEADER, created_location


class ConfigurationAPIView(APIView):
    """Lectura con JWT de cualquier rol; escritura solo con el permiso empresa:configurar."""

    authentication_classes = [EventsJWTAuthentication]

    def get_permissions(self):
        if self.request.method in SAFE_METHODS:
            return [IsAuthenticated()]
        return [IsAuthenticated(), CanConfigureCompany()]


class ConfigurationConflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "conflict"
    default_detail = "La configuración entra en conflicto con un recurso existente."


class DuplicateServiceCode(ConfigurationConflict):
    default_code = "duplicate_code"
    default_detail = "Ya existe un servicio con ese código."


class ServiceInUse(ConfigurationConflict):
    default_code = "service_in_use"
    default_detail = "El servicio está asociado a eventos o políticas."


def _service_has_dependencies(service_id):
    return (
        Event.objects.filter(service_id=service_id).exists()
        or SlaPolicy.objects.filter(service_id=service_id).exists()
        or RecurrencePolicy.objects.filter(service_id=service_id).exists()
    )


def _is_duplicate_service_code(error):
    cause = error.__cause__ or error
    constraint_name = getattr(getattr(cause, "diag", None), "constraint_name", None)
    if constraint_name:
        return constraint_name == "business_service_code_key"
    return "UNIQUE constraint failed: business_service.code" in str(cause)


def _ensure_default_matrix():
    for (impact, urgency), priority in DEFAULT_MATRIX.items():
        PriorityMatrix.objects.get_or_create(
            impact=impact,
            urgency=urgency,
            defaults={"priority": priority, "created_by_ref": "system"},
        )


def _matrix_cells():
    rows = {
        (row.impact, row.urgency): row
        for row in PriorityMatrix.objects.filter(
            impact__in=Impact.values, urgency__in=Urgency.values
        )
    }
    return [rows[(impact, urgency)] for impact in Impact.values for urgency in Urgency.values]


class BusinessServiceListCreateView(ConfigurationAPIView):
    @extend_schema(
        operation_id="listBusinessServices",
        description="Devuelve el catálogo paginado de servicios.",
        parameters=[
            OpenApiParameter("limit", int, description="Máximo de resultados (hasta 200)."),
            OpenApiParameter("offset", int, description="Número de resultados a omitir."),
        ],
        responses={
            200: OpenApiResponse(
                response=BusinessServiceConfigPageSerializer,
                description="Página del catálogo de servicios",
            ),
            401: OpenApiResponse(response=ErrorSerializer, description="JWT ausente o inválido"),
        },
    )
    def get(self, request):
        queryset = BusinessService.objects.all().order_by("name", "id")
        paginator = EventLimitOffsetPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(
            BusinessServiceConfigSerializer(page, many=True).data
        )

    @extend_schema(
        operation_id="createBusinessService",
        description=(
            "Crea un servicio. El código debe ser único; los duplicados responden 409 y los "
            "datos inválidos responden 422."
        ),
        request={"application/json": BusinessServiceConfigCreateSerializer},
        parameters=[LOCATION_HEADER],
        responses={
            201: OpenApiResponse(
                response=BusinessServiceConfigSerializer, description="Servicio creado"
            ),
            401: OpenApiResponse(response=ErrorSerializer, description="JWT ausente o inválido"),
            403: OpenApiResponse(response=ErrorSerializer, description="Permiso insuficiente"),
            409: OpenApiResponse(response=ErrorSerializer, description="Código duplicado"),
            422: OpenApiResponse(response=ErrorSerializer, description="Datos inválidos"),
        },
    )
    def post(self, request):
        serializer = BusinessServiceConfigCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        code = serializer.validated_data["code"]
        if BusinessService.objects.filter(code=code).exists():
            raise DuplicateServiceCode()

        actor_ref = get_actor_ref(request)
        try:
            with transaction.atomic():
                service = serializer.save(
                    created_by_ref=actor_ref,
                    updated_by_ref=actor_ref,
                )
        except IntegrityError as error:
            if _is_duplicate_service_code(error):
                raise DuplicateServiceCode() from error
            raise

        return Response(
            BusinessServiceConfigSerializer(service).data,
            status=status.HTTP_201_CREATED,
            headers={"Location": created_location(request, "service-detail", id=service.pk)},
        )


class BusinessServiceDetailView(ConfigurationAPIView):
    @extend_schema(
        operation_id="getBusinessService",
        description="Devuelve un servicio por su identificador.",
        responses={
            200: OpenApiResponse(response=BusinessServiceConfigSerializer, description="Servicio"),
            401: OpenApiResponse(response=ErrorSerializer, description="JWT ausente o inválido"),
            404: OpenApiResponse(response=ErrorSerializer, description="Servicio no encontrado"),
        },
    )
    def get(self, request, id):
        service = get_object_or_404(BusinessService, pk=id)
        return Response(BusinessServiceConfigSerializer(service).data)

    @extend_schema(
        operation_id="updateBusinessService",
        description=(
            "Actualiza parcialmente un servicio. El campo code es inmutable; intentar cambiarlo "
            "responde 422."
        ),
        request={"application/json": BusinessServiceConfigPatchSerializer},
        responses={
            200: OpenApiResponse(
                response=BusinessServiceConfigSerializer, description="Servicio actualizado"
            ),
            401: OpenApiResponse(response=ErrorSerializer, description="JWT ausente o inválido"),
            403: OpenApiResponse(response=ErrorSerializer, description="Permiso insuficiente"),
            404: OpenApiResponse(response=ErrorSerializer, description="Servicio no encontrado"),
            422: OpenApiResponse(response=ErrorSerializer, description="Datos inválidos"),
        },
    )
    def patch(self, request, id):
        return self._update(request, id, partial=True)

    @extend_schema(
        operation_id="replaceBusinessService",
        description=(
            "Reemplaza los campos editables de un servicio. Requiere name, importance e "
            "is_active; code puede omitirse o repetirse sin cambios."
        ),
        request={"application/json": BusinessServiceConfigPutSerializer},
        responses={
            200: OpenApiResponse(
                response=BusinessServiceConfigSerializer, description="Servicio reemplazado"
            ),
            401: OpenApiResponse(response=ErrorSerializer, description="JWT ausente o inválido"),
            403: OpenApiResponse(response=ErrorSerializer, description="Permiso insuficiente"),
            404: OpenApiResponse(response=ErrorSerializer, description="Servicio no encontrado"),
            422: OpenApiResponse(response=ErrorSerializer, description="Datos inválidos"),
        },
    )
    def put(self, request, id):
        return self._update(request, id, partial=False)

    def _update(self, request, id, *, partial):
        service = get_object_or_404(BusinessService, pk=id)
        serializer_class = (
            BusinessServiceConfigPatchSerializer if partial else BusinessServiceConfigPutSerializer
        )
        serializer = serializer_class(service, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        service = serializer.save(updated_by_ref=get_actor_ref(request))
        return Response(BusinessServiceConfigSerializer(service).data)

    @extend_schema(
        operation_id="deleteBusinessService",
        description=(
            "Elimina el servicio solo si no está asociado a eventos, políticas SLA o políticas "
            "de recurrencia; si está en uso responde 409."
        ),
        responses={
            204: OpenApiResponse(description="Servicio eliminado"),
            401: OpenApiResponse(response=ErrorSerializer, description="JWT ausente o inválido"),
            403: OpenApiResponse(response=ErrorSerializer, description="Permiso insuficiente"),
            404: OpenApiResponse(response=ErrorSerializer, description="Servicio no encontrado"),
            409: OpenApiResponse(response=ErrorSerializer, description="Servicio en uso"),
        },
    )
    def delete(self, request, id):
        try:
            with transaction.atomic():
                service = get_object_or_404(BusinessService.objects.select_for_update(), pk=id)
                if _service_has_dependencies(service.pk):
                    raise ServiceInUse()
                service.delete()
        except IntegrityError as error:
            if _service_has_dependencies(id):
                raise ServiceInUse() from error
            raise
        return Response(status=status.HTTP_204_NO_CONTENT)


class PriorityMatrixView(ConfigurationAPIView):
    @extend_schema(
        operation_id="listPriorityMatrix",
        description=(
            "Devuelve las nueve combinaciones de impacto y urgencia en orden determinista, "
            "completando las celdas que aún no estén configuradas."
        ),
        responses={
            200: OpenApiResponse(
                response=PriorityMatrixPageSerializer,
                description="Las nueve celdas de la matriz de prioridad",
            ),
            401: OpenApiResponse(response=ErrorSerializer, description="JWT ausente o inválido"),
        },
    )
    def get(self, request):
        with transaction.atomic():
            _ensure_default_matrix()
            cells = _matrix_cells()
        return Response({"items": PriorityMatrixCellSerializer(cells, many=True).data})


class PriorityMatrixCellView(ConfigurationAPIView):
    @extend_schema(
        operation_id="updatePriorityMatrixCell",
        description="Actualiza la prioridad base de una celda de la matriz.",
        parameters=[
            OpenApiParameter("impact", str, enum=Impact.values, location=OpenApiParameter.PATH),
            OpenApiParameter("urgency", str, enum=Urgency.values, location=OpenApiParameter.PATH),
        ],
        request={"application/json": PriorityMatrixCellUpdateSerializer},
        responses={
            200: OpenApiResponse(
                response=PriorityMatrixCellSerializer, description="Celda actualizada"
            ),
            401: OpenApiResponse(response=ErrorSerializer, description="JWT ausente o inválido"),
            403: OpenApiResponse(response=ErrorSerializer, description="Permiso insuficiente"),
            422: OpenApiResponse(response=ErrorSerializer, description="Datos inválidos"),
        },
    )
    def put(self, request, impact, urgency):
        path_serializer = PriorityMatrixCellUpdateSerializer(data=request.data)
        path_errors = {}
        if impact not in Impact.values:
            path_errors["impact"] = f'"{impact}" no es un impacto válido.'
        if urgency not in Urgency.values:
            path_errors["urgency"] = f'"{urgency}" no es una urgencia válida.'
        if path_errors:
            raise ValidationError(path_errors)
        path_serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            cell, _ = PriorityMatrix.objects.get_or_create(
                impact=impact,
                urgency=urgency,
                defaults={
                    "priority": DEFAULT_MATRIX[(impact, urgency)],
                    "created_by_ref": "system",
                },
            )
            cell.priority = path_serializer.validated_data["priority"]
            cell.updated_by_ref = get_actor_ref(request)
            cell.save(update_fields=["priority", "updated_by_ref", "updated_at"])
        return Response(PriorityMatrixCellSerializer(cell).data)
