"""API REST de problemas (contrato: contracts/problems/openapi.yaml, prefijo /api/problems/v1)."""

from collections.abc import Mapping

from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response

from core.audit import record_write
from core.errors import Conflict, KnowledgeUnavailable
from core.filters import filter_by_boolean, filter_by_choices, search_text
from core.knowledge import ArticleStatus, check_article_for_request
from core.permissions import check_create, check_update
from core.schemas import (
    BIGINT_PATH_ID,
    IDENTITY_ERRORS,
    INVALID_DATA,
    KNOWLEDGE_ERRORS,
    NOT_FOUND,
    PAGE_OUT_OF_RANGE,
    ErrorSerializer,
)
from problems.models import KnownError, Problem, ProblemIncident
from problems.serializers import (
    IncidentLinkSerializer,
    KnownErrorCreateSerializer,
    KnownErrorReadSerializer,
    KnownErrorUpdateSerializer,
    ProblemCreateSerializer,
    ProblemIncidentReadSerializer,
    ProblemReadSerializer,
    ProblemUpdateSerializer,
    StateChangeSerializer,
)

# Parámetro del contrato -> (campo del modelo, opciones).
LIST_FILTERS = {
    "estado": ("status", Problem.Status),
    "prioridad": ("priority", Problem.Priority),
    "origen": ("origin", Problem.Origin),
}


@extend_schema_view(
    list=extend_schema(
        operation_id="listProblemas",
        parameters=[
            OpenApiParameter(param, enum=choices.values)
            for param, (_, choices) in LIST_FILTERS.items()
        ],
        responses={
            **IDENTITY_ERRORS,
            200: ProblemReadSerializer,
            400: INVALID_DATA,
            404: PAGE_OUT_OF_RANGE,
        },
    ),
    create=extend_schema(
        operation_id="createProblema",
        request=ProblemCreateSerializer,
        responses={**IDENTITY_ERRORS, 201: ProblemReadSerializer, 400: INVALID_DATA},
    ),
    retrieve=extend_schema(
        operation_id="getProblema",
        parameters=[BIGINT_PATH_ID],
        responses={**IDENTITY_ERRORS, 200: ProblemReadSerializer, 404: NOT_FOUND},
    ),
    partial_update=extend_schema(
        operation_id="updateProblema",
        parameters=[BIGINT_PATH_ID],
        request=ProblemUpdateSerializer,
        responses={
            **IDENTITY_ERRORS,
            200: ProblemReadSerializer,
            400: INVALID_DATA,
            404: NOT_FOUND,
        },
    ),
    change_state=extend_schema(
        operation_id="changeProblemaEstado",
        parameters=[BIGINT_PATH_ID],
        request=StateChangeSerializer,
        responses={
            **IDENTITY_ERRORS,
            200: ProblemReadSerializer,
            400: INVALID_DATA,
            404: NOT_FOUND,
            409: OpenApiResponse(
                ErrorSerializer,
                description="Transición no permitida desde el estado actual",
                examples=[
                    OpenApiExample(
                        "transicion_invalida",
                        value={
                            "codigo": "transicion_invalida",
                            "detalle": "No se puede pasar de cerrado a en_analisis.",
                        },
                        response_only=True,
                        status_codes=["409"],
                    )
                ],
            ),
        },
    ),
)
class ProblemViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """Sin PUT ni DELETE: el router no los enruta y DRF responde 405."""

    queryset = Problem.objects.all()
    permission_resource = "problems"
    serializer_class = ProblemReadSerializer

    def get_queryset(self):
        queryset = Problem.objects.order_by("-created_at", "-id")
        if self.action == "list":
            return filter_by_choices(queryset, self.request.query_params, LIST_FILTERS)
        if self.action in {"change_state", "partial_update", "unlink_incident", "link_incident"}:
            # Bloquea la fila para que dos cambios simultáneos no partan del mismo estado.
            return queryset.select_for_update()
        return queryset

    def create(self, request, *args, **kwargs):
        serializer = ProblemCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        check_create(request.user, serializer.validated_data)
        problem = serializer.save()
        record_write(request, "problems.create", problem.pk)
        return Response(ProblemReadSerializer(problem).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        with transaction.atomic():
            problem = self.get_object()
            serializer = ProblemUpdateSerializer(problem, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            check_update(request.user, problem, serializer.validated_data)
            problem = serializer.save()
            record_write(request, "problems.partial_update", problem.pk)
        return Response(ProblemReadSerializer(problem).data)

    @action(detail=True, methods=["post"], url_path="estado")
    def change_state(self, request, *args, **kwargs):
        with transaction.atomic():
            problem = self.get_object()
            serializer = StateChangeSerializer(problem, data=request.data)
            serializer.is_valid(raise_exception=True)
            problem = serializer.save()
            record_write(request, "problems.change_state", problem.pk)
        return Response(ProblemReadSerializer(problem).data)

    # --- Incidentes vinculados (#272) ------------------------------------------------------------

    @extend_schema(
        operation_id="listProblemaIncidentes",
        parameters=[BIGINT_PATH_ID],
        responses={
            **IDENTITY_ERRORS,
            200: ProblemIncidentReadSerializer(many=True),
            404: NOT_FOUND,
        },
    )
    @action(detail=True, methods=["get"], url_path="incidentes", pagination_class=None)
    def incidents(self, request, *args, **kwargs):
        """Arreglo sin paginar, del vínculo más antiguo al más reciente."""
        problem = self.get_object()
        links = problem.incidents.order_by("linked_at", "id")
        return Response(ProblemIncidentReadSerializer(links, many=True).data)

    @extend_schema(
        operation_id="linkProblemaIncidente",
        parameters=[BIGINT_PATH_ID],
        request=IncidentLinkSerializer,
        responses={
            **IDENTITY_ERRORS,
            201: ProblemIncidentReadSerializer,
            400: INVALID_DATA,
            404: NOT_FOUND,
            409: OpenApiResponse(
                ErrorSerializer,
                description="El incidente ya está vinculado a este problema",
                examples=[
                    OpenApiExample(
                        "incidente_ya_vinculado",
                        value={
                            "codigo": "incidente_ya_vinculado",
                            "detalle": "1045 ya está vinculado a PRB-42.",
                        },
                        response_only=True,
                        status_codes=["409"],
                    )
                ],
            ),
        },
    )
    @incidents.mapping.post
    @transaction.atomic
    def link_incident(self, request, *args, **kwargs):
        problem = self.get_object()
        serializer = IncidentLinkSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        incident_id = serializer.validated_data["incident_id"]
        try:
            # El savepoint deja usable la transacción si la UniqueConstraint rechaza el alta.
            with transaction.atomic():
                link = ProblemIncident.objects.create(problem=problem, incident_id=incident_id)
                record_write(request, "problems.link_incident", problem.pk)
        except IntegrityError:
            if not problem.incidents.filter(incident_id=incident_id).exists():
                raise
            raise Conflict(
                f"{incident_id} ya está vinculado a PRB-{problem.pk}.",
                error_code="incidente_ya_vinculado",
            ) from None
        return Response(ProblemIncidentReadSerializer(link).data, status=status.HTTP_201_CREATED)

    @extend_schema(
        operation_id="unlinkProblemaIncidente",
        parameters=[
            BIGINT_PATH_ID,
            OpenApiParameter(
                "incidente_id",
                OpenApiTypes.STR,
                OpenApiParameter.PATH,
                description="ID del incidente en el servicio de Incidencias",
            ),
        ],
        request=None,
        responses={
            **IDENTITY_ERRORS,
            204: None,
            409: OpenApiResponse(
                ErrorSerializer,
                description="Propuesta #258: el vínculo conserva evidencia de un episodio",
            ),
            404: OpenApiResponse(
                ErrorSerializer,
                description="El problema no existe o el incidente no está vinculado a él",
            ),
        },
    )
    @action(
        detail=True,
        methods=["delete"],
        # Sin límite de longitud en la ruta: un ID que no existe da el 404 JSON, no el de Django.
        # El grupo se llama como el parámetro del contrato ({incidente_id}).
        url_path=r"incidentes/(?P<incidente_id>[^/]+)",
        pagination_class=None,
    )
    def unlink_incident(self, request, *args, **kwargs):
        incident_id = kwargs["incidente_id"]
        try:
            with transaction.atomic():
                problem = self.get_object()
                deleted, _ = problem.incidents.filter(incident_id=incident_id).delete()
                if not deleted:
                    raise NotFound(f"{incident_id} no está vinculado a PRB-{problem.pk}.")
                record_write(request, "problems.unlink_incident", problem.pk)
        except ProtectedError:
            raise Conflict(
                "El vínculo conserva evidencia de un episodio y no puede eliminarse.",
                error_code="vinculo_protegido",
            ) from None
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- Errores conocidos (#273) --------------------------------------------------------------------

# Parámetro del contrato -> campo del modelo.
KNOWN_ERROR_BOOLEAN_FILTERS = {"activo": "is_active"}
# Campos en los que busca ``q`` (título, descripción, causa raíz y workaround).
KNOWN_ERROR_SEARCH_FIELDS = ("title", "description", "root_cause", "workaround")


# Respuesta de Knowledge -> mensaje del 400 en campos.articulo_kb_id (#265).
KB_REJECTIONS = {
    ArticleStatus.DRAFT: "El artículo de KB no está publicado.",
    ArticleStatus.ARCHIVED: "El artículo de KB está archivado.",
    ArticleStatus.NOT_FOUND: "No existe el artículo de KB o no tienes acceso a él.",
    ArticleStatus.FORBIDDEN: "No tienes permiso para consultar este artículo de KB.",
}


def verify_kb_article(request, article_id):
    """Solo se enlaza un artículo publicado que Knowledge confirmó; ``""`` no consulta KB."""
    if not article_id:
        return
    result = check_article_for_request(request, article_id)
    if result.is_linkable:
        return
    if result.status is ArticleStatus.UNAVAILABLE:
        raise KnowledgeUnavailable()
    raise ValidationError({"articulo_kb_id": KB_REJECTIONS[result.status]})


@extend_schema_view(
    list=extend_schema(
        operation_id="listErroresConocidos",
        parameters=[
            OpenApiParameter("activo", OpenApiTypes.BOOL),
            OpenApiParameter(
                "q",
                OpenApiTypes.STR,
                description="Búsqueda por texto en título, descripción, causa raíz y workaround",
            ),
        ],
        responses={
            **IDENTITY_ERRORS,
            200: KnownErrorReadSerializer,
            400: INVALID_DATA,
            404: PAGE_OUT_OF_RANGE,
        },
    ),
    create=extend_schema(
        operation_id="createErrorConocido",
        request=KnownErrorCreateSerializer,
        responses={
            **KNOWLEDGE_ERRORS,
            201: KnownErrorReadSerializer,
            400: OpenApiResponse(
                ErrorSerializer, description="Datos inválidos o `problema_id` inexistente"
            ),
        },
    ),
    retrieve=extend_schema(
        operation_id="getErrorConocido",
        parameters=[BIGINT_PATH_ID],
        responses={**IDENTITY_ERRORS, 200: KnownErrorReadSerializer, 404: NOT_FOUND},
    ),
    partial_update=extend_schema(
        operation_id="updateErrorConocido",
        parameters=[BIGINT_PATH_ID],
        request=KnownErrorUpdateSerializer,
        responses={
            **KNOWLEDGE_ERRORS,
            200: KnownErrorReadSerializer,
            400: INVALID_DATA,
            404: NOT_FOUND,
        },
    ),
)
class KnownErrorViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """Sin PUT ni DELETE: el router no los enruta y DRF responde 405."""

    queryset = KnownError.objects.all()
    permission_resource = "known_errors"
    serializer_class = KnownErrorReadSerializer

    def get_queryset(self):
        queryset = KnownError.objects.order_by("-created_at", "-id")
        if self.action == "partial_update":
            return queryset.select_for_update()
        if self.action == "list":
            params = self.request.query_params
            queryset = filter_by_boolean(queryset, params, KNOWN_ERROR_BOOLEAN_FILTERS)
            queryset = search_text(queryset, params, KNOWN_ERROR_SEARCH_FIELDS)
        return queryset

    def create(self, request, *args, **kwargs):
        serializer = KnownErrorCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        # Sin bloqueos ni transacción mientras se espera a KB; un 403 no llega a consultarla.
        self.check_object_permissions(request, serializer.validated_data["problem"])
        verify_kb_article(request, serializer.validated_data.get("kb_article_id", ""))
        with transaction.atomic():
            parent = get_object_or_404(
                Problem.objects.select_for_update(), pk=serializer.validated_data["problem"].pk
            )
            self.check_object_permissions(request, parent)
            serializer.validated_data["problem"] = parent
            known_error = serializer.save()
            record_write(request, "known_errors.create", known_error.pk)
        return Response(KnownErrorReadSerializer(known_error).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        if isinstance(request.data, Mapping) and request.data.get("articulo_kb_id"):
            self.verify_kb_article_before_lock(request, kwargs["pk"])
        with transaction.atomic():
            reference = get_object_or_404(KnownError.objects.only("problem_id"), pk=kwargs["pk"])
            # Siempre padre antes que hijo: serializa autorización con reasignación.
            self.authorization_problem = get_object_or_404(
                Problem.objects.select_for_update(), pk=reference.problem_id
            )
            known_error = self.get_object()
            serializer = KnownErrorUpdateSerializer(known_error, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            known_error = serializer.save()
            record_write(request, "known_errors.partial_update", known_error.pk)
        return Response(KnownErrorReadSerializer(known_error).data)

    def verify_kb_article_before_lock(self, request, pk):
        """404, 403 y 400 sin bloquear filas; luego KB. Todo se repite tras el bloqueo."""
        current = get_object_or_404(KnownError.objects.select_related("problem"), pk=pk)
        self.authorization_problem = current.problem
        self.check_object_permissions(request, current)
        serializer = KnownErrorUpdateSerializer(current, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        verify_kb_article(request, serializer.validated_data.get("kb_article_id", ""))
