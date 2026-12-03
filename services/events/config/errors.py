from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse
from django.views import defaults


def is_events_api_request(request):
    path = request.path_info.rstrip("/")
    return (
        path == "/api/v1"
        or path.startswith("/api/v1/")
        or path == "/api/events/v1"
        or path.startswith("/api/events/v1/")
    )


def error_response(status_code, code, detail):
    return JsonResponse({"code": code, "detail": detail}, status=status_code)


def bad_request(request, exception=None):
    if not is_events_api_request(request):
        return defaults.bad_request(request, exception=exception)
    if isinstance(exception, RequestDataTooBig):
        return error_response(
            413, "request_too_large", "El cuerpo de la solicitud excede el límite."
        )
    return error_response(400, "bad_request", "La solicitud no es válida.")


def page_not_found(request, exception):
    if not is_events_api_request(request):
        return defaults.page_not_found(request, exception=exception)
    return error_response(404, "not_found", "Recurso no encontrado.")


def server_error(request):
    if not is_events_api_request(request):
        return defaults.server_error(request)
    return error_response(500, "internal_error", "Error interno del servidor.")
