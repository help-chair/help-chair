"""Piezas de documentación OpenAPI (drf-spectacular) comunes a las vistas del servicio.

Solo describen el esquema: el cuerpo real de los errores lo produce ``core.errors``.
"""

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse
from rest_framework import serializers

# Parámetro {id} de los artículos: las rutas aceptan cualquier segmento (un id que no sea UUID es
# un 400, no un 404 de URL), así que el esquema declara el UUID del contrato de forma explícita.
ARTICLE_ID = OpenApiParameter("id", OpenApiTypes.UUID, location=OpenApiParameter.PATH)

# Desafío que DRF envía en todo 401 (``AccessAuthentication.authenticate_header``).
AUTHENTICATION_CHALLENGE = {
    "description": "Desafío de autenticación, sin credenciales ni tokens.",
    "schema": {"type": "string", "enum": ["Bearer"]},
}


def document_authentication_challenge(result, generator, request, public):
    """Postprocesado: cada 401 documenta la cabecera ``WWW-Authenticate`` que se envía."""
    for path_item in result.get("paths", {}).values():
        for operation in path_item.values():
            response = isinstance(operation, dict) and operation.get("responses", {}).get("401")
            if response:
                response.setdefault("headers", {})["WWW-Authenticate"] = AUTHENTICATION_CHALLENGE
    return result


class ErrorSerializer(serializers.Serializer):
    """Esquema ``Error`` del contrato: ``{codigo, detalle, campos?}``."""

    codigo = serializers.CharField(help_text="Código estable del error, p. ej. no_encontrado.")
    detalle = serializers.CharField(help_text="Mensaje legible en español.")
    campos = serializers.DictField(
        child=serializers.CharField(),
        required=False,
        help_text="Errores por campo (400): {campo: mensaje}.",
    )


# Respuestas de error reutilizables, con las descripciones de contracts/knowledge/openapi.yaml.
INVALID_DATA = OpenApiResponse(
    ErrorSerializer, description="Formato, campo o filtro inválido; campos desconocidos incluidos."
)
NOT_FOUND = OpenApiResponse(
    ErrorSerializer, description="Recurso o página inexistente, o artículo no accesible."
)
NOT_EDITABLE = OpenApiResponse(
    ErrorSerializer, description="El artículo no está en estado borrador editable."
)
UNAVAILABLE = OpenApiResponse(
    ErrorSerializer, description="Servicio temporalmente no disponible; nunca una lista vacía."
)

UNAUTHENTICATED = OpenApiResponse(ErrorSerializer, description="Credencial ausente o inválida.")
FORBIDDEN = OpenApiResponse(ErrorSerializer, description="Operación sin autorización de dominio.")
