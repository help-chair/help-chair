"""Autenticación y permisos con el JWT de Accesos.

Incidencias no firma tokens: los verifica con la clave pública de Accesos (`JWT_JWKS_URL` o
`JWT_PUBLIC_KEY`), igual que Eventos. Un token es válido si su firma, emisor y vencimiento son
correctos y trae los claims de Accesos (`sub`, `empresa`, `rol`, `permisos`). Si `EMPRESA_ID`
está definido, el claim `empresa` debe coincidir: un stack nunca acepta tokens de otra empresa.
Además cada incidente guarda su `company_id` y toda consulta se filtra por la empresa del
token: aunque dos empresas compartieran base de datos, una nunca vería los datos de la otra.

Se pregunta por **permiso**, no por rol (los permisos viajan en el claim `permisos`):

| Operación | Permiso |
|---|---|
| Listar, ver, historial y registrar | `tickets:ver` (sin `tickets:atender` solo ve lo suyo) |
| Actualizar (asignar, cambiar estado…) | `tickets:atender` |
| Escalar y marcar escalamientos como llamados | `tickets:escalar` |
| Encuesta de satisfacción | quien reportó el incidente |

Con `JWT_AUTH_ENABLED=false` (pruebas aisladas, Schemathesis o desarrollo sin Accesos) no se
exige token. Por omisión se activa sola en cuanto hay una clave configurada.
"""

from functools import cached_property, lru_cache

from django.conf import settings
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from jwt.exceptions import InvalidKeyError
from rest_framework.permissions import BasePermission
from rest_framework_simplejwt.authentication import JWTStatelessUserAuthentication
from rest_framework_simplejwt.backends import TokenBackend
from rest_framework_simplejwt.exceptions import InvalidToken, TokenBackendError
from rest_framework_simplejwt.models import TokenUser

TICKETS_VIEW = "tickets:ver"
TICKETS_ATTEND = "tickets:atender"
TICKETS_ESCALATE = "tickets:escalar"

# Acciones de la API y el permiso que exige cada una.
ACTION_PERMISSIONS = {
    "list": TICKETS_VIEW,
    "retrieve": TICKETS_VIEW,
    "history": TICKETS_VIEW,
    "create": TICKETS_VIEW,
    "survey": TICKETS_VIEW,
    "partial_update": TICKETS_ATTEND,
    "update": TICKETS_ATTEND,
    "escalate": TICKETS_ESCALATE,
    "mark_called": TICKETS_ESCALATE,
}


def jwt_enabled() -> bool:
    return bool(getattr(settings, "JWT_AUTH_ENABLED", False))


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
        and token.get("token_type", "access") == "access"
    )


class AccessTokenUser(TokenUser):
    """Usuario sin estado armado con los claims del JWT de Accesos; su id es el claim `sub`."""

    @cached_property
    def role(self) -> str:
        return self.token["rol"]

    @cached_property
    def company(self) -> str:
        return self.token["empresa"]

    @cached_property
    def permissions(self) -> frozenset[str]:
        return frozenset(self.token["permisos"])


class AccessJWTAuthentication(JWTStatelessUserAuthentication):
    """Valida el JWT de Accesos cuando `JWT_AUTH_ENABLED` está activo."""

    def authenticate(self, request):
        if not jwt_enabled():
            return None
        return super().authenticate(request)

    def get_validated_token(self, raw_token):
        config = settings.SIMPLE_JWT
        backend = _token_backend(
            config["ALGORITHM"],
            config.get("VERIFYING_KEY") or "",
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


class AccessJWTAuthenticationScheme(OpenApiAuthenticationExtension):
    target_class = "incidents.authentication.AccessJWTAuthentication"
    name = "bearerAuth"

    def get_security_definition(self, auto_schema):
        return {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}


def token_permissions(request) -> frozenset[str]:
    """Permisos del claim `permisos`; sin claim, ninguno (falla cerrado)."""
    return frozenset(getattr(request.user, "permissions", frozenset()))


def actor_id(request) -> str:
    """ID (claim `sub`) de quien llama, o vacío si el JWT está desactivado."""
    if not jwt_enabled():
        return ""
    return str(getattr(request.user, "id", "") or "")


def current_company(request) -> str:
    """Empresa de quien llama: claim `empresa` del JWT o, sin JWT, la del stack (`EMPRESA_ID`)."""
    if jwt_enabled():
        return str(getattr(getattr(request, "user", None), "company", "") or "")
    return getattr(settings, "EMPRESA_ID", "") or ""


def can_attend(request) -> bool:
    """True si quien llama atiende incidentes (o si el JWT está desactivado)."""
    return not jwt_enabled() or TICKETS_ATTEND in token_permissions(request)


class IncidentsPermission(BasePermission):
    """Exige un JWT de Accesos con el permiso que pide cada operación."""

    message = "Se requiere un token JWT válido emitido por Accesos."

    def has_permission(self, request, view) -> bool:
        if not jwt_enabled():
            return True
        user = getattr(request, "user", None)
        if not user or not getattr(user, "is_authenticated", False):
            return False
        required = ACTION_PERMISSIONS.get(getattr(view, "action", None), TICKETS_ATTEND)
        if required not in token_permissions(request):
            self.message = f"Tu rol no tiene el permiso {required}."
            return False
        return True

    def has_object_permission(self, request, view, obj) -> bool:
        if can_attend(request):
            return True
        reported_by = getattr(obj, "reported_by", None)
        if reported_by is None:
            reported_by = getattr(getattr(obj, "incident", None), "reported_by", None)
        self.message = "Solo puedes ver tus propios incidentes."
        return reported_by == actor_id(request)
