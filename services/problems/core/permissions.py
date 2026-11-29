"""Permisos por operación: None significa pendiente, nunca acceso abierto."""

from django.conf import settings
from rest_framework.permissions import BasePermission

OPERATION_PERMISSIONS = dict.fromkeys(
    (
        "problems.list",
        "problems.retrieve",
        "problems.create",
        "problems.partial_update",
        "problems.change_state",
        "problems.incidents",
        "problems.link_incident",
        "problems.unlink_incident",
        "known_errors.list",
        "known_errors.retrieve",
        "known_errors.create",
        "known_errors.partial_update",
    )
)


class OperationPermission(BasePermission):
    message = "Operación sin permisos de dominio acordados."

    def has_permission(self, request, view):
        resource = getattr(view, "permission_resource", None)
        action = getattr(view, "action", None)
        operation = f"{resource}.{action}" if resource and action else None
        required = OPERATION_PERMISSIONS.get(operation)
        user = request.user
        permissions = getattr(user, "permissions", None)
        return bool(
            user
            and user.is_authenticated
            and isinstance(required, frozenset)
            and required
            and isinstance(permissions, frozenset)
            and required <= permissions
            and getattr(user, "company", None) == settings.ACCESS_IDENTITY["company"]
        )

    def has_object_permission(self, request, view, obj):
        # Las reglas de visibilidad aún no están acordadas, incluso para admin.
        return False
