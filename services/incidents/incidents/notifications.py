"""Notificaciones por correo (Fase 4 · ROADMAP: `send_mail`, Mailpit en testing).

- Al **registrar** y al **resolver** un incidente se avisa a quien lo reportó, si dejó
  `reporter_email`. El aviso de resolución invita a responder la encuesta de satisfacción.
- Los **escalamientos** y las alertas de **SLA** (por vencer y vencido) van a la mesa de
  servicio: `INCIDENT_ALERT_EMAILS` (lista separada por comas).

Un correo que falla nunca rompe la operación: se registra en el log y se sigue (plan B del
ROADMAP: la bitácora del incidente conserva el hecho). Con `INCIDENT_NOTIFICATIONS_ENABLED=false`
no se envía nada.
"""

from __future__ import annotations

import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction

logger = logging.getLogger(__name__)


def _enabled() -> bool:
    return bool(getattr(settings, "INCIDENT_NOTIFICATIONS_ENABLED", True))


def alert_recipients() -> list[str]:
    return [email for email in getattr(settings, "INCIDENT_ALERT_EMAILS", []) if email]


def _deliver(subject: str, body: str, recipients: list[str], *, kind: str, incident_id) -> bool:
    if not _enabled() or not recipients:
        return False
    try:
        send_mail(
            subject,
            body,
            settings.DEFAULT_FROM_EMAIL,
            recipients,
            fail_silently=False,
        )
    except Exception:  # noqa: BLE001 - el correo nunca rompe el flujo del incidente
        logger.exception(
            "incident_notification_failed", extra={"kind": kind, "incident_id": incident_id}
        )
        return False
    logger.info("incident_notification_sent", extra={"kind": kind, "incident_id": incident_id})
    return True


def _later(func, *args, **kwargs) -> None:
    """Envía después del commit: si la transacción se revierte, no sale ningún correo."""
    transaction.on_commit(lambda: func(*args, **kwargs))


def _summary(incident) -> str:
    lines = [
        f"Incidente: {incident.code}",
        f"Título: {incident.title}",
        f"Prioridad: {incident.get_priority_display()}",
        f"Estado: {incident.get_status_display()}",
    ]
    if incident.affected_service:
        lines.append(f"Servicio afectado: {incident.affected_service}")
    if incident.sla_due_at:
        lines.append(f"Vence SLA: {incident.sla_due_at:%Y-%m-%d %H:%M} UTC")
    return "\n".join(lines)


def notify_created(incident) -> None:
    if incident.reporter_email:
        _later(
            _deliver,
            f"[{incident.code}] Registramos tu incidente",
            "Recibimos tu reporte y ya está en la mesa de servicio.\n\n" + _summary(incident),
            [incident.reporter_email],
            kind="created",
            incident_id=incident.pk,
        )


def notify_resolved(incident) -> None:
    if incident.reporter_email:
        notes = f"\n\nSolución: {incident.resolution_notes}" if incident.resolution_notes else ""
        _later(
            _deliver,
            f"[{incident.code}] Tu incidente fue resuelto",
            "El servicio se restableció. Si el problema sigue, pide reabrirlo; si no, "
            "califica la atención en la encuesta de satisfacción del incidente.\n\n"
            + _summary(incident)
            + notes,
            [incident.reporter_email],
            kind="resolved",
            incident_id=incident.pk,
        )


def notify_escalated(incident, escalation) -> None:
    origin = "automático (SLA vencido)" if escalation.automatic else escalation.escalated_by
    _later(
        _deliver,
        f"[{incident.code}] Escalado a Nivel {escalation.level}",
        f"Escalado por: {origin}\nMotivo: {escalation.reason}\n\n" + _summary(incident),
        alert_recipients(),
        kind="escalated",
        incident_id=incident.pk,
    )


def notify_sla_warning(incident) -> bool:
    return _deliver(
        f"[{incident.code}] SLA por vencer",
        "El incidente está cerca de su fecha objetivo de resolución.\n\n" + _summary(incident),
        alert_recipients(),
        kind="sla_warning",
        incident_id=incident.pk,
    )


def notify_response_overdue(incident) -> bool:
    return _deliver(
        f"[{incident.code}] Atención vencida",
        "Nadie ha atendido el incidente dentro del SLA de atención.\n\n" + _summary(incident),
        alert_recipients(),
        kind="response_overdue",
        incident_id=incident.pk,
    )


def notify_sla_breached(incident) -> bool:
    return _deliver(
        f"[{incident.code}] SLA vencido",
        "El incidente superó su fecha objetivo de resolución.\n\n" + _summary(incident),
        alert_recipients(),
        kind="sla_breached",
        incident_id=incident.pk,
    )
