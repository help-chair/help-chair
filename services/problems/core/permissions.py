"""Política #255: rol firmado, permiso existente y responsabilidad del problema."""

from django.conf import settings
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission

from core.identity import Identity

SUPPORT = frozenset({"agente_n1", "agente_n2", "administrador"})
EDITORS = frozenset({"agente_n2", "administrador"})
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
    **dict.fromkeys(WRITE, frozenset({"tickets:atender"})),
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
            and user.role == "administrador"
            and assignment_only(request)
            and "empresa:configurar" in user.permissions
        ):
            return True
        roles = SUPPORT if operation in READ | REGISTER else EDITORS
        return bool(
            isinstance(required, frozenset)
            and required
            and required <= user.permissions
            and user.role in roles
        )

    def has_object_permission(self, request, view, obj):
        if not self.has_permission(request, view):
            return False
        operation = operation_for(view)
        if operation in READ | REGISTER or request.user.role == "administrador":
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
    if (
        user.role == "administrador"
        and data.get("assignee_id", "")
        and "empresa:configurar" not in user.permissions
    ):
        raise PermissionDenied("Asignar un responsable requiere empresa:configurar.")
    if user.role == "agente_n1" and (
        data.get("root_cause", "")
        or data.get("assignee_id", "")
        or data.get("origin", "manual") != "manual"
    ):
        raise PermissionDenied(
            "N1 registra problemas manuales sin causa confirmada ni responsable."
        )
    if user.role == "agente_n2" and data.get("assignee_id", "") not in {"", user.id}:
        raise PermissionDenied("N2 solo puede asignarse el problema a sí mismo.")


def check_update(user, problem, data):
    if "assignee_id" in data and data["assignee_id"] != problem.assignee_id:
        admin = user.role == "administrador" and "empresa:configurar" in user.permissions
        take = (
            user.role == "agente_n2"
            and not problem.assignee_id
            and data == {"assignee_id": user.id}
        )
        if not (admin or take):
            raise PermissionDenied("La reasignación requiere autorización administrativa.")
    if set(data) - {"assignee_id"} and "tickets:atender" not in user.permissions:
        raise PermissionDenied()
