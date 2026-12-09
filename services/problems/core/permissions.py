"""Política #255: permisos firmados y responsabilidad del problema."""

from django.conf import settings
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission

from core.identity import Identity

SUPPORT = frozenset(
    {"tickets:atender", "tickets:escalar", "tickets:resolver", "empresa:configurar"}
)
TECHNICAL = frozenset({"tickets:atender", "tickets:resolver"})
READ = frozenset(
    {
        "problems.list",
        "problems.retrieve",
        "problems.incidents",
        "known_errors.list",
        "known_errors.retrieve",
    }
)
REGISTER = frozenset({"problems.create", "problems.link_incident"})
WRITE = frozenset(
    {
        "problems.partial_update",
        "problems.change_state",
        "problems.unlink_incident",
        "known_errors.create",
        "known_errors.partial_update",
    }
)
OPERATION_PERMISSIONS = {
    **dict.fromkeys(READ, frozenset({"tickets:ver"})),
    **dict.fromkeys(REGISTER, frozenset({"tickets:escalar"})),
    **dict.fromkeys(WRITE, TECHNICAL),
}


def operation_for(view):
    resource, action = getattr(view, "permission_resource", None), getattr(view, "action", None)
    return f"{resource}.{action}" if resource and action else None


def assignment_only(request):
    return isinstance(request.data, dict) and set(request.data) == {"asignado_a_id"}


class OperationPermission(BasePermission):
    message = "Operación sin autorización para este problema."

    def has_permission(self, request, view):
        user = request.user
        if not (
            isinstance(user, Identity)
            and user.is_authenticated
            and user.company == settings.ACCESS_IDENTITY["company"]
        ):
            return False
        method = getattr(request, "method", None)
        if method and method not in getattr(view, "allowed_methods", [method]):
            return True  # Autenticado: 405 sin consultar objetos.
        operation = operation_for(view)
        required = OPERATION_PERMISSIONS.get(operation)
        if (
            operation == "problems.partial_update"
            and assignment_only(request)
            and "empresa:configurar" in user.permissions
        ):
            return True
        return bool(
            isinstance(required, frozenset)
            and required
            and required <= user.permissions
            and (operation not in READ or bool(user.permissions & SUPPORT))
        )

    def has_object_permission(self, request, view, obj):
        if not self.has_permission(request, view):
            return False
        operation = operation_for(view)
        if operation in READ | REGISTER or "empresa:configurar" in request.user.permissions:
            return True
        problem = getattr(view, "authorization_problem", None)
        if problem is None:
            problem = obj if hasattr(obj, "assignee_id") else obj.problem
        if problem.assignee_id == request.user.id:
            return True
        return bool(
            operation == "problems.partial_update"
            and not problem.assignee_id
            and assignment_only(request)
            and request.data["asignado_a_id"] == request.user.id
        )


def check_create(user, data):
    if "empresa:configurar" in user.permissions:
        return
    if "tickets:resolver" in user.permissions:
        if data.get("assignee_id", "") not in {"", user.id}:
            raise PermissionDenied("Asignar a otra persona requiere empresa:configurar.")
        return
    if (
        data.get("root_cause", "")
        or data.get("assignee_id", "")
        or data.get("origin", "manual") != "manual"
    ):
        raise PermissionDenied(
            "El alta sin capacidad técnica debe ser manual y sin responsable ni causa."
        )


def check_update(user, problem, data):
    if "assignee_id" in data and data["assignee_id"] != problem.assignee_id:
        admin = "empresa:configurar" in user.permissions
        take = (
            TECHNICAL <= user.permissions
            and not problem.assignee_id
            and data == {"assignee_id": user.id}
        )
        if not (admin or take):
            raise PermissionDenied("La reasignación requiere autorización administrativa.")
    if set(data) - {"assignee_id"} and not TECHNICAL <= user.permissions:
        raise PermissionDenied()
