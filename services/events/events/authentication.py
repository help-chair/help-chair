"""Autenticación con el JWT de Accesos.

Eventos no firma tokens: solo los verifica con la clave pública de Accesos (JWT_PUBLIC_KEY o
JWT_JWKS_URL) y el algoritmo asimétrico acordado (JWT_ALGORITHM). Un token es válido si su firma,
emisor y vencimiento son correctos y trae los claims de Accesos: sub, empresa, rol y permisos.
Si EMPRESA_ID está definido, el claim empresa debe coincidir con la empresa del stack.
request.user queda como AccessTokenUser, que expone el rol, la empresa y los permisos.
"""

from functools import cached_property, lru_cache

from django.conf import settings
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from jwt.exceptions import InvalidKeyError
from rest_framework.authentication import get_authorization_header
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import BasePermission
from rest_framework_simplejwt.authentication import JWTStatelessUserAuthentication
from rest_framework_simplejwt.backends import TokenBackend
from rest_framework_simplejwt.exceptions import InvalidToken, TokenBackendError
from rest_framework_simplejwt.models import TokenUser


class EventsJWTAuthenticationScheme(OpenApiAuthenticationExtension):
    target_class = "events.authentication.EventsJWTAuthentication"
    name = "bearerAuth"

    def get_security_definition(self, auto_schema):
        return {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}


class OptionalEventsJWTAuthenticationScheme(OpenApiAuthenticationExtension):
    target_class = "events.authentication.OptionalEventsJWTAuthentication"
    name = "optionalBearerAuth"

    def get_security_definition(self, auto_schema):
        return {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}


@lru_cache(maxsize=4)
def _token_backend(algorithm, public_key, jwks_url, issuer):
    return TokenBackend(
        algorithm=algorithm,
        verifying_key=public_key,
        issuer=issuer,
        jwk_url=jwks_url or None,
    )


def _is_text(value, *, max_length=None) -> bool:
    return (
        isinstance(value, str) and bool(value) and (max_length is None or len(value) <= max_length)
    )


def _has_access_claims(token) -> bool:
    permissions = token.get("permisos")
    return (
        _is_text(token.get("sub"), max_length=64)
        and _is_text(token.get("empresa"))
        and _is_text(token.get("rol"))
        and isinstance(permissions, list)
        and all(isinstance(permission, str) for permission in permissions)
        and token.get("token_type") == "access"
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


class AccessTokenUser(TokenUser):
    """Usuario sin estado armado con los claims del JWT de Accesos; su id es el claim sub."""

    @cached_property
    def role(self) -> str:
        return self.token["rol"]

    @cached_property
    def company(self) -> str:
        return self.token["empresa"]

    @cached_property
    def permissions(self) -> frozenset[str]:
        return frozenset(self.token["permisos"])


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
    """Valida el JWT de Accesos y entrega un AccessTokenUser como request.user."""

    def get_validated_token(self, raw_token):
        config = settings.SIMPLE_JWT
        backend = _token_backend(
            config["ALGORITHM"],
            config.get("VERIFYING_KEY", ""),
            config.get("JWK_URL") or "",
            config.get("ISSUER"),
        )
        try:
            token = backend.decode(raw_token.decode("utf-8"))
        except (InvalidKeyError, UnicodeDecodeError, TokenBackendError) as error:
            raise InvalidToken("El JWT es inválido o expiró.") from error
        if not _has_access_claims(token):
            raise InvalidToken("El JWT no contiene los claims requeridos por Accesos.")
        company = getattr(settings, "EMPRESA_ID", "")
        if company and token["empresa"] != company:
            raise InvalidToken("El JWT pertenece a otra empresa.")
        return token

    def get_user(self, validated_token):
        return AccessTokenUser(validated_token)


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


class CanConfigureCompany(BasePermission):
    """Escritura de configuración: solo el permiso empresa:configurar (rol administrador)."""

    message = "Se requiere el permiso empresa:configurar."

    def has_permission(self, request, view):
        return "empresa:configurar" in getattr(request.user, "permissions", frozenset())
