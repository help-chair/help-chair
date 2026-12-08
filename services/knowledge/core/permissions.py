"""Matriz adoptada #255: permisos firmados y empresa, sin privilegios implícitos."""

from django.conf import settings
from rest_framework.permissions import BasePermission

from core.identity import PERMISSIONS, Identity

READ = frozenset({"tickets:ver"})
WRITE = frozenset({"tickets:atender"})
SENIOR = frozenset({"tickets:resolver"})
EDITORIAL = WRITE | SENIOR | {"tickets:escalar"}
OPERATION_PERMISSIONS = {
    "articles.list": READ,
    "articles.retrieve": READ,
    "articles.create": WRITE,
    "articles.update": WRITE,
    "articles.publish": EDITORIAL,
    "articles.archive": EDITORIAL,
    "solutions.list": READ,
    "articles.usage": READ,
    "articles.feedback": READ,
    # #266: métricas de gestión; agregados de audiencia soporte, capacidad de resolución.
    "articles.metrics": READ | WRITE | SENIOR,
}


class OperationPermission(BasePermission):
    message = "Operación no autorizada."

    def has_permission(self, request, view):
        operation = getattr(view, "operation", None)
        required = OPERATION_PERMISSIONS.get(operation) if isinstance(operation, str) else None
        user = request.user
        if not (
            isinstance(user, Identity)
            and user.is_authenticated
            and user.company == settings.ACCESS_IDENTITY["company"]
            and isinstance(required, frozenset)
            and required
            and required <= PERMISSIONS
            and required <= user.permissions
        ):
            return False
        return True

    def has_object_permission(self, request, view, obj):
        return False  # El filtro y la propiedad concretos pertenecen a articles.access.
