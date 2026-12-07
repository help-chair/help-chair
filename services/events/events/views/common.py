"""Utilidades compartidas por las vistas: la cabecera Location de las respuestas 201.

La API responde en dos prefijos (/api/events/v1 por el gateway y /api/v1 directo). La URL del
recurso creado se arma con el espacio de nombres de la ruta por la que llegó la petición, así
quien entra por el gateway recibe una ruta que el ingress sí enruta.
"""

from django.urls import reverse
from drf_spectacular.utils import OpenApiParameter

PUBLIC_NAMESPACE = "events"

LOCATION_HEADER = OpenApiParameter(
    "Location",
    str,
    OpenApiParameter.HEADER,
    response=[201],
    description=(
        "Ruta del recurso creado, con el mismo prefijo por el que llegó la petición "
        "(`/api/events/v1/...` desde el gateway o `/api/v1/...` en llamadas directas)."
    ),
)


def created_location(request, url_name, **kwargs) -> str:
    """Ruta del recurso creado en el mismo prefijo de la petición."""
    match = getattr(request, "resolver_match", None)
    namespace = (match.namespace if match else "") or PUBLIC_NAMESPACE
    return reverse(f"{namespace}:{url_name}", kwargs=kwargs)
