from .errors import error_response, is_events_api_request


class APIErrorResponseMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if not is_events_api_request(request):
            return response

        status_code = response.status_code
        if status_code == 500:
            return error_response(500, "internal_error", "Error interno del servidor.")
        if status_code == 413:
            return error_response(
                413, "request_too_large", "El cuerpo de la solicitud excede el límite."
            )
        if status_code not in {400, 404, 405, 415}:
            return response
        if response.headers.get("Content-Type", "").startswith("application/json"):
            return response

        errors = {
            400: ("bad_request", "La solicitud no es válida."),
            404: ("not_found", "Recurso no encontrado."),
            405: ("method_not_allowed", "Método no permitido."),
            415: ("unsupported_media_type", "Tipo de contenido no soportado."),
        }
        code, detail = errors[status_code]
        return error_response(status_code, code, detail)
