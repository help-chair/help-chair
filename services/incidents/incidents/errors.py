"""Forma única de los errores de la API: `{codigo, detalle, campos?}` (#508).

Es la misma que usa Accesos (`services/access/core/errors.py`) y la que ya lee
`frontend/src/api/client.ts`. DRF devolvería `{"detail": ...}` o `{"campo": ["..."]}` y
SimpleJWT escribe en inglés; este manejador los unifica:

- `codigo`: identificador estable para el código (p. ej. `datos_invalidos`, `no_encontrado`).
- `detalle`: mensaje en español para mostrar a la persona.
- `campos`: solo en errores de validación, un mensaje por campo.

Un error no previsto responde 500 con un mensaje genérico: la traza va al log, nunca a la
respuesta. Una violación de integridad de la base de datos responde 409.
"""

import logging

from django.db import IntegrityError
from django.http import JsonResponse
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler
from rest_framework.views import set_rollback

logger = logging.getLogger(__name__)

CODES_BY_STATUS = {
    400: "datos_invalidos",
    401: "no_autenticado",
    403: "permiso_denegado",
    404: "no_encontrado",
    405: "metodo_no_permitido",
    406: "no_aceptable",
    409: "conflicto",
    415: "tipo_no_soportado",
    429: "demasiadas_solicitudes",
    500: "error_interno",
}

# Códigos de DRF y SimpleJWT traducidos al vocabulario de Help Chair.
TRANSLATED_CODES = {
    "invalid": "datos_invalidos",
    "parse_error": "json_invalido",
    "not_authenticated": "no_autenticado",
    "authentication_failed": "token_invalido",
    "token_not_valid": "token_invalido",
    "permission_denied": "permiso_denegado",
    "not_found": "no_encontrado",
    "method_not_allowed": "metodo_no_permitido",
    "unsupported_media_type": "tipo_no_soportado",
    "throttled": "demasiadas_solicitudes",
}

TRANSLATED_MESSAGES = {
    "Authentication credentials were not provided.": "Falta el token de Accesos (Bearer).",
    "Given token not valid for any token type": "El token es inválido o ya expiró.",
    "Token is invalid or expired": "El token es inválido o ya expiró.",
    "Token is invalid": "El token es inválido o ya expiró.",
    "No Incident matches the given query.": "No se encontró el incidente.",
    "No Escalation matches the given query.": "No se encontró el escalamiento.",
    "Not found.": "No se encontró el recurso.",
}

# Mensajes de DRF que llevan datos variables (y en inglés): se reemplazan por código.
MESSAGES_BY_CODE = {
    "json_invalido": "El cuerpo de la petición no es JSON válido.",
    "metodo_no_permitido": "Este método no está permitido en este recurso.",
    "tipo_no_soportado": "Solo se acepta `application/json`.",
    "no_aceptable": "No se puede responder en el formato pedido.",
    "demasiadas_solicitudes": "Demasiadas solicitudes. Espera un momento e inténtalo de nuevo.",
}

FIELDS_MESSAGE = "Revisa los campos marcados."
INTERNAL_MESSAGE = "Ocurrió un error interno. Inténtalo de nuevo en un momento."
CONFLICT_MESSAGE = "La operación choca con datos que ya existen."


def _text(value) -> str:
    """Aplana la lista de mensajes que DRF guarda por campo en una sola cadena."""
    if isinstance(value, list | tuple):
        return " ".join(_text(item) for item in value)
    if isinstance(value, dict):
        return " ".join(_text(item) for item in value.values())
    return str(value)


def _code(exc, status_code: int) -> str:
    detail = getattr(exc, "detail", None)
    code = getattr(detail, "code", None)
    if code is None and isinstance(detail, dict):
        code = detail.get("code")
        if isinstance(code, list | tuple):
            code = code[0] if code else None
    if code is None:
        code = getattr(exc, "default_code", None)
    code = str(code) if code else CODES_BY_STATUS.get(status_code, "error")
    return TRANSLATED_CODES.get(code, code)


def error_body(code: str, detail: str, fields: dict | None = None) -> dict:
    body: dict[str, object] = {"codigo": code, "detalle": detail}
    if fields:
        body["campos"] = fields
    return body


def exception_handler(exc, context):
    if isinstance(exc, IntegrityError):
        set_rollback()
        logger.warning("incident_api_integrity_error", exc_info=exc)
        return Response(error_body("conflicto", CONFLICT_MESSAGE), status=status.HTTP_409_CONFLICT)

    response = drf_exception_handler(exc, context)
    if response is None:
        # No es una excepción de la API: se registra completa y se responde sin detalles.
        set_rollback()
        logger.exception("incident_api_unhandled_error", exc_info=exc)
        return Response(
            error_body("error_interno", INTERNAL_MESSAGE),
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    fields: dict[str, str] = {}
    data = response.data
    if isinstance(data, dict) and set(data) - {"detail", "code", "messages"}:
        fields = {name: _text(value) for name, value in data.items()}
        general = fields.pop("non_field_errors", "") or fields.pop("detail", "")
        detail = general or FIELDS_MESSAGE
    elif isinstance(data, dict):
        detail = _text(data.get("detail", ""))
    else:
        detail = _text(data)
    detail = TRANSLATED_MESSAGES.get(detail.strip(), detail) or FIELDS_MESSAGE

    code = _code(exc, response.status_code)
    detail = MESSAGES_BY_CODE.get(code, detail)
    response.data = error_body(code, detail, fields)
    return response


def json_404(request, exception=None):
    return JsonResponse(error_body("no_encontrado", "No se encontró el recurso."), status=404)


def json_500(request):
    return JsonResponse(error_body("error_interno", INTERNAL_MESSAGE), status=500)
