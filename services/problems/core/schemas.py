"""Piezas de documentación OpenAPI (drf-spectacular) comunes a todas las vistas del servicio.

Solo describen el esquema: el cuerpo real de los errores lo produce ``core.errors``.
"""

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema_field
from rest_framework import serializers

# Desafío que DRF envía en todo 401 (``authenticate_header`` de la autenticación del servicio).
AUTHENTICATION_CHALLENGE = {
    "description": "Desafío de autenticación, sin credenciales ni tokens.",
    "schema": {"type": "string", "enum": ["Bearer"]},
}


@extend_schema_field(OpenApiTypes.INT64)
class BigIntegerIdField(serializers.IntegerField):
    """ID de un ``BigAutoField``: el esquema lo documenta como ``int64``, como el contrato.

    drf-spectacular solo emite ``int64`` si el campo tiene un ``max_value`` fuera de int32, y
    ``ModelSerializer`` no se lo pone a los ``AutoField``.
    """


@extend_schema_field(OpenApiTypes.INT64)
class BigIntegerPrimaryKeyField(serializers.PrimaryKeyRelatedField):
    """``PrimaryKeyRelatedField`` hacia un modelo con ``BigAutoField``, documentado como int64."""


# Parámetro {id} de las rutas de detalle: el router lo deduce del modelo sin formato.
BIGINT_PATH_ID = OpenApiParameter(
    "id", OpenApiTypes.INT64, OpenApiParameter.PATH, description="ID del recurso."
)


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


# Respuestas de error reutilizables, con las descripciones de contracts/problems/openapi.yaml.
INVALID_DATA = OpenApiResponse(ErrorSerializer, description="Datos inválidos")
NOT_FOUND = OpenApiResponse(ErrorSerializer, description="Recurso inexistente")
PAGE_OUT_OF_RANGE = OpenApiResponse(ErrorSerializer, description="Página fuera de rango")
IDENTITY_ERRORS = {
    401: OpenApiResponse(ErrorSerializer, description="Identidad ausente o inválida"),
    403: OpenApiResponse(ErrorSerializer, description="Operación sin permiso acordado"),
    503: OpenApiResponse(ErrorSerializer, description="Verificación de identidad no disponible"),
}

# Alta y PATCH de errores conocidos: el 503 también cubre conocimiento_no_disponible (#265).
KNOWLEDGE_ERRORS = {
    **IDENTITY_ERRORS,
    503: OpenApiResponse(
        ErrorSerializer,
        description="Verificación de identidad o de la Base de Conocimiento no disponible",
    ),
}
