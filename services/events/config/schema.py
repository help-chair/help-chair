"""Ganchos de drf-spectacular."""


def exclude_public_alias(endpoints, **kwargs):
    """La ruta pública /api/events/v1/ es un alias de /api/v1/: el contrato se genera una sola vez.

    Sin este filtro el esquema traería cada operación dos veces (/events y /api/events/v1/events)
    y rompería las pruebas de contrato.
    """
    return [endpoint for endpoint in endpoints if not endpoint[0].startswith("/api/events/v1/")]
