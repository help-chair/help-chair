"""Documenta en el contrato la forma única de los errores (`incidents/errors.py`)."""

ERROR_SCHEMA = {
    "type": "object",
    "description": "Error de la API. Misma forma en todos los servicios de Help Chair.",
    "required": ["codigo", "detalle"],
    "properties": {
        "codigo": {"type": "string", "description": "Código estable, p. ej. `datos_invalidos`."},
        "detalle": {"type": "string", "description": "Mensaje en español para mostrar."},
        "campos": {
            "type": "object",
            "additionalProperties": {"type": "string"},
            "description": "Un mensaje por campo inválido (solo en errores de validación).",
        },
    },
}

ERRORS = {
    "400": "Datos inválidos o transición no permitida.",
    "401": "Falta el JWT de Accesos o es inválido.",
    "403": "El rol no tiene el permiso que pide la operación.",
    "404": "No existe o pertenece a otra empresa o a otro usuario.",
}


def add_error_responses(result, generator, request, public):
    """Hook de drf-spectacular: agrega el esquema `Error` y las respuestas 400–404."""
    result.setdefault("components", {}).setdefault("schemas", {})["Error"] = ERROR_SCHEMA
    ref = {"$ref": "#/components/schemas/Error"}
    for path, operations in result.get("paths", {}).items():
        for method, operation in operations.items():
            responses = operation.setdefault("responses", {})
            for code, description in ERRORS.items():
                if code == "400" and method == "get" and "{id}" in path:
                    continue
                if code == "404" and "{id}" not in path:
                    continue
                responses.setdefault(
                    code,
                    {"description": description, "content": {"application/json": {"schema": ref}}},
                )
    return result
