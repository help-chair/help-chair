"""Matriz cerrada hasta acuerdo de permisos de dominio con Accesos y consumidores."""

from rest_framework.permissions import BasePermission

from core.identity import PERMISSIONS, Identity

OPERATION_PERMISSIONS = dict.fromkeys(
    (
        "articles.list",
        "articles.retrieve",
        "articles.create",
        "articles.update",
    )
)


class OperationPermission(BasePermission):
    message = "Operación sin autorización de dominio acordada."

    def has_permission(self, request, view):
        operation = getattr(view, "operation", None)
        required = OPERATION_PERMISSIONS.get(operation) if isinstance(operation, str) else None
        user = request.user
        return bool(
            isinstance(user, Identity)
            and user.is_authenticated
            and isinstance(required, frozenset)
            and required
            and required <= PERMISSIONS
            and required <= user.permissions
        )

    def has_object_permission(self, request, view, obj):
        # Las reglas de visibilidad de objetos aún no están acordadas.
        return False
