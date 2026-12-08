import json
import uuid

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from .public_services import (
    PublicApiError,
    create_company_registration,
    evaluate_subdomain_availability,
    get_company_status,
    lookup_company,
    verify_company_email,
)


def _parse_json_body(request) -> tuple[object | None, JsonResponse | None]:
    if not request.body:
        return {}, None
    try:
        return json.loads(request.body.decode("utf-8")), None
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, JsonResponse(
            {"code": "invalid_json", "detail": "El cuerpo no es un JSON válido."},
            status=400,
        )


def _error_response(exc: PublicApiError) -> JsonResponse:
    return JsonResponse(exc.to_payload(), status=exc.http_status)


@require_GET
def subdomain_availability_view(_request, subdomain: str):
    data = evaluate_subdomain_availability(subdomain)
    return JsonResponse(data, status=200)


@csrf_exempt
@require_POST
def company_register_view(request):
    payload, err_resp = _parse_json_body(request)
    if err_resp is not None:
        return err_resp

    try:
        result = create_company_registration(payload)
    except PublicApiError as exc:
        return _error_response(exc)

    return JsonResponse(result.body, status=result.http_status)


@csrf_exempt
@require_POST
def company_verify_view(request):
    payload, err_resp = _parse_json_body(request)
    if err_resp is not None:
        return err_resp

    try:
        result = verify_company_email(payload)
    except PublicApiError as exc:
        return _error_response(exc)

    return JsonResponse(result.body, status=result.http_status)


@require_GET
def company_status_view(request, registration_id: uuid.UUID):
    tracking_token = request.headers.get("X-Tracking-Token")
    try:
        result = get_company_status(str(registration_id), tracking_token)
    except PublicApiError as exc:
        return _error_response(exc)

    return JsonResponse(result.body, status=result.http_status)


@csrf_exempt
@require_POST
def company_lookup_view(request):
    payload, err_resp = _parse_json_body(request)
    if err_resp is not None:
        return err_resp

    try:
        result = lookup_company(payload)
    except PublicApiError as exc:
        return _error_response(exc)

    return JsonResponse(result.body, status=result.http_status)
