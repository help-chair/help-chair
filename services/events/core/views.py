import logging

from django.db import connection
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from events.models.choices import OutboxStatus
from events.models.outbox import OutboxMessage

logger = logging.getLogger(__name__)


def check_database() -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")


@require_GET
def live(request):
    """Liveness: el proceso responde."""
    return JsonResponse({"status": "ok"})


@require_GET
def ready(request):
    """Readiness: el proceso responde Y la base de datos es alcanzable."""
    try:
        check_database()
    except Exception:
        logger.exception("readiness: la base de datos no responde")
        return JsonResponse({"status": "unavailable", "database": "down"}, status=503)
    try:
        outbox_pending = OutboxMessage.objects.filter(status=OutboxStatus.PENDING).count()
    except Exception:
        logger.exception("readiness: no se pudo contar el outbox")
        outbox_pending = None
    return JsonResponse({"status": "ok", "database": "up", "outbox_pending": outbox_pending})
