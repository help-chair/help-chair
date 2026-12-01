def drop_gateway_prefix(endpoints):
    """La ruta /api/events/v1 es el mismo API que /api/v1 (el ingress no recorta el prefijo)."""
    return [e for e in endpoints if not e[0].startswith("/api/events/")]
