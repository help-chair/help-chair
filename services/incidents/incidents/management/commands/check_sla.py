"""Monitor de SLA (Fase 4): alertas de vencimiento y escalamiento automático.

Cada pasada revisa los incidentes abiertos con fecha objetivo y el reloj corriendo:

- **Atención vencida** (#507): nadie asignó el incidente ni lo sacó de «nuevo» antes de
  `response_due_at`; marca `response_breached_at` y avisa una sola vez.
- **Por vencer** (queda menos de `INCIDENT_SLA_WARNING_PERCENT` del SLA): avisa una sola vez a
  `INCIDENT_ALERT_EMAILS` y lo anota en el historial.
- **Vencido**: marca `sla_breached_at`, avisa y, con `INCIDENT_SLA_AUTO_ESCALATE`, sube un nivel
  de soporte (hasta el 3) con un escalamiento automático pendiente de llamada.

Es idempotente: correrlo dos veces seguidas no repite avisos ni escalamientos.

    python manage.py check_sla                 # una pasada (CronJob)
    python manage.py check_sla --loop 60       # proceso permanente, una pasada por minuto
"""

import logging
import signal
import threading

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from incidents import notifications
from incidents.models import NOT_ESCALABLE, EscalationError, Incident, IncidentHistory
from incidents.sla import warning_threshold

logger = logging.getLogger(__name__)

SLA_ACTOR = "sistema-sla"


def check_sla(now=None) -> dict[str, int]:
    """Una pasada del monitor. Devuelve cuántos avisos y escalamientos hizo."""
    now = now or timezone.now()
    result = {"warned": 0, "breached": 0, "escalated": 0, "response_overdue": 0}
    _check_response(now, result)
    candidates = (
        Incident.objects.filter(sla_due_at__isnull=False, sla_paused_at__isnull=True)
        .exclude(status__in=NOT_ESCALABLE)
        .filter(sla_breached_at__isnull=True)
        .order_by("sla_due_at")
    )
    for incident_id in candidates.values_list("pk", flat=True):
        with transaction.atomic():
            incident = Incident.objects.select_for_update().filter(pk=incident_id).first()
            if incident is None or incident.status in NOT_ESCALABLE:
                continue
            if incident.sla_breached_at is None and now >= incident.sla_due_at:
                _breach(incident, now, result)
            elif (
                incident.sla_warning_sent_at is None
                and incident.sla_due_at - now <= warning_threshold(incident.priority)
            ):
                _warn(incident, now, result)
    if any(result.values()):
        logger.info("incident_sla_check", extra=result)
    return result


def _check_response(now, result) -> None:
    """SLA de atención: un solo aviso cuando vence sin que nadie haya atendido el incidente."""
    overdue = Incident.objects.filter(
        responded_at__isnull=True,
        response_breached_at__isnull=True,
        response_due_at__lte=now,
    ).exclude(status__in=NOT_ESCALABLE)
    for incident_id in overdue.values_list("pk", flat=True):
        with transaction.atomic():
            incident = Incident.objects.select_for_update().filter(pk=incident_id).first()
            if incident is None or incident.responded_at or incident.response_breached_at:
                continue
            incident.response_breached_at = now
            Incident.objects.filter(pk=incident.pk).update(response_breached_at=now)
            _record(incident, "response_breached_at", None, now.isoformat())
            transaction.on_commit(lambda i=incident: notifications.notify_response_overdue(i))
            result["response_overdue"] += 1


def _record(incident, field, old, new) -> None:
    IncidentHistory.objects.create(
        incident=incident,
        changed_by=SLA_ACTOR,
        field_name=field,
        old_value=old,
        new_value=new,
    )


def _warn(incident, now, result) -> None:
    Incident.objects.filter(pk=incident.pk).update(sla_warning_sent_at=now)
    _record(incident, "sla_warning_sent_at", None, now.isoformat())
    transaction.on_commit(lambda: notifications.notify_sla_warning(incident))
    result["warned"] += 1


def _breach(incident, now, result) -> None:
    # También en memoria: escalate() guarda la instancia y no debe pisar estas marcas.
    incident.sla_breached_at = now
    incident.sla_warning_sent_at = incident.sla_warning_sent_at or now
    Incident.objects.filter(pk=incident.pk).update(
        sla_breached_at=now, sla_warning_sent_at=incident.sla_warning_sent_at
    )
    _record(incident, "sla_breached_at", None, now.isoformat())
    transaction.on_commit(lambda: notifications.notify_sla_breached(incident))
    result["breached"] += 1
    if not getattr(settings, "INCIDENT_SLA_AUTO_ESCALATE", True):
        return
    try:
        incident.escalate(
            "SLA de resolución vencido: escalamiento automático.", SLA_ACTOR, automatic=True
        )
    except EscalationError:
        return  # ya está en el nivel 3: solo queda la alerta
    result["escalated"] += 1


class Command(BaseCommand):
    help = "Revisa el SLA de los incidentes abiertos: avisa, marca vencidos y escala."

    def add_arguments(self, parser):
        parser.add_argument(
            "--loop",
            type=int,
            default=0,
            metavar="SEGUNDOS",
            help="Repite cada N segundos hasta recibir SIGTERM (0 = una sola pasada).",
        )

    def handle(self, *args, **options):
        interval = options["loop"]
        if interval < 0:
            raise CommandError("--loop debe ser 0 o positivo.")
        if not interval:
            self.stdout.write(str(check_sla()))
            return

        stop = threading.Event()
        for name in ("SIGTERM", "SIGINT"):
            if hasattr(signal, name):
                signal.signal(getattr(signal, name), lambda *_: stop.set())
        logger.info("incident_sla_monitor_started", extra={"interval": interval})
        while not stop.is_set():
            try:
                check_sla()
            except Exception:  # noqa: BLE001 - el monitor sigue vivo ante un fallo puntual
                logger.exception("incident_sla_check_failed")
            stop.wait(interval)
