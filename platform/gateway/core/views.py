import logging

from django.db import connection, connections
from django.db.utils import OperationalError
from django.http import JsonResponse
from django.views.decorators.http import require_GET

logger = logging.getLogger(__name__)


def check_database() -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")


def health_ready(request):
    try:
        with connections["default"].cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except OperationalError:
        return JsonResponse({"status": "not_ready", "db": "error"}, status=503)
    return JsonResponse({"status": "ready", "db": "ok"}, status=200)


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
    return JsonResponse({"status": "ok", "database": "up"})
