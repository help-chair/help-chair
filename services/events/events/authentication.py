from functools import lru_cache

from django.conf import settings
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from jwt.exceptions import InvalidKeyError
from rest_framework.authentication import get_authorization_header
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import BasePermission
from rest_framework_simplejwt.authentication import JWTStatelessUserAuthentication
from rest_framework_simplejwt.backends import TokenBackend
from rest_framework_simplejwt.exceptions import InvalidToken, TokenBackendError


class EventsJWTAuthenticationScheme(OpenApiAuthenticationExtension):
    target_class = "events.authentication.EventsJWTAuthentication"
    name = "bearerAuth"

    def get_security_definition(self, auto_schema):
        return {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}


@lru_cache(maxsize=4)
def _token_backend(public_key, jwks_url, issuer):
    return TokenBackend(
        algorithm="RS256",
        verifying_key=public_key,
        issuer=issuer,
        jwk_url=jwks_url or None,
    )


def raw_bearer_token(request) -> str | None:
    """JWT tal como llegó, para reenviarlo a la KB con la identidad del usuario."""
    parts = get_authorization_header(request).split()
    if len(parts) != 2 or parts[0].lower() != b"bearer":
        return None
    try:
        return parts[1].decode("ascii")
    except UnicodeDecodeError:
        return None


class MethodScopedJWTMixin:
    jwt_methods = frozenset()
    permission_methods = frozenset()

    def get_authenticators(self):
        request = getattr(self, "request", None)
        if request is not None and request.method in self.jwt_methods:
            return [EventsJWTAuthentication()]
        return []

    def get_permissions(self):
        request = getattr(self, "request", None)
        if request is not None and request.method in self.permission_methods:
            return [CanAttendTickets()]
        return super().get_permissions()


class EventsJWTAuthentication(JWTStatelessUserAuthentication):
    """Valida JWT de Accesos con los claims requeridos por el servicio."""

    def get_validated_token(self, raw_token):
        config = settings.SIMPLE_JWT
        backend = _token_backend(
            config.get("VERIFYING_KEY", ""),
            config.get("JWK_URL") or "",
            config.get("ISSUER"),
        )
        try:
            token = backend.decode(raw_token.decode("utf-8"))
        except (InvalidKeyError, UnicodeDecodeError, TokenBackendError) as error:
            raise InvalidToken("El JWT es inválido o expiró.") from error
        subject = token.get("sub")
        role = token.get("rol")
        permissions = token.get("permisos")
        if (
            not isinstance(subject, str)
            or not subject
            or len(subject) > 64
            or not isinstance(role, str)
            or not role
            or not isinstance(permissions, list)
            or any(not isinstance(permission, str) for permission in permissions)
            or token.get("token_type") != "access"
        ):
            raise InvalidToken("El JWT no contiene los claims requeridos por Accesos.")
        return token


class OptionalEventsJWTAuthentication(EventsJWTAuthentication):
    """Autentica el POST de eventos cuando trae Bearer; conserva su acceso anónimo."""

    def authenticate(self, request):
        if request.method != "POST":
            return None
        header = self.get_header(request)
        if header is None:
            return None
        parts = header.split()
        if len(parts) != 2 or parts[0].lower() != b"bearer":
            raise AuthenticationFailed("Authorization debe usar Bearer.")
        return super().authenticate(request)


class CanAttendTickets(BasePermission):
    message = "Se requiere el permiso tickets:atender."

    def has_permission(self, request, view):
        permissions = request.auth.get("permisos", []) if request.auth else []
        return "tickets:atender" in permissions
