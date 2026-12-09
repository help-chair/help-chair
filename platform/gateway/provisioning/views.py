import hmac
import json
import os

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from .models import ProvisioningNotification, TenantProvisioningRecord
from .services import (
    NotificationValidationError,
    OutOfOrderSequenceError,
    process_provisioning_notification,
)


def _expected_token() -> str:
    token_file = (
        getattr(settings, "PROVISIONER_NOTIFY_TOKEN_FILE", "")
        or os.environ.get("PROVISIONER_NOTIFY_TOKEN_FILE", "")
    ).strip()
    if token_file:
        with open(token_file, encoding="utf-8") as fh:
            return fh.read().strip()
    return (
        getattr(settings, "PROVISIONER_NOTIFY_TOKEN", "")
        or os.environ.get("PROVISIONER_NOTIFY_TOKEN", "")
    ).strip()


def _is_authorized(request) -> bool:
    expected = _expected_token()
    if not expected:
        return False
    auth_header = request.headers.get("Authorization", "")
    prefix = "Bearer "
    if not auth_header.startswith(prefix):
        return False
    provided = auth_header[len(prefix) :].strip()
    return hmac.compare_digest(provided, expected)


@require_GET
def health_live(_request):
    return JsonResponse({"status": "ok"})


@require_GET
def health_ready(_request):
    return JsonResponse({"status": "ready"})


@csrf_exempt
@require_POST
def provisioning_notification_view(request):
    if not _is_authorized(request):
        return JsonResponse({"error": "unauthorized"}, status=401)

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({"error": "invalid_json"}, status=400)

    idempotency_key = request.headers.get("Idempotency-Key")

    try:
        result = process_provisioning_notification(
            payload,
            notification_model=ProvisioningNotification,
            record_model=TenantProvisioningRecord,
            idempotency_header=idempotency_key,
        )
    except NotificationValidationError as exc:
        return JsonResponse({"error": "invalid_payload", "detail": str(exc)}, status=400)
    except OutOfOrderSequenceError as exc:
        return JsonResponse({"error": "out_of_order", "detail": str(exc)}, status=409)

    return JsonResponse(result.body, status=result.http_status)
