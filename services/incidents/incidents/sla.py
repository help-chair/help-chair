"""SLA de atención y de resolución de incidentes (D-11).

Hay dos fechas límite:

- **Atención** (`response_due_at`): primera respuesta de la mesa de servicio, que se cumple al
  asignar el incidente o sacarlo de «nuevo». Por omisión: P1 = 15 min, P2 = 1 h, P3 = 4 h y
  P4 = 8 h (`INCIDENT_SLA_RESPONSE_MINUTES`).
- **Resolución** (`sla_due_at`): servicio restablecido.

Cada fecha sale de una de dos fuentes:

- **Eventos**: si el evento que originó el incidente ya trae `resolution_due_at` (política de SLA
  del catálogo de Eventos), se respeta tal cual.
- **Local**: si no, se calcula con las horas por prioridad de `INCIDENT_SLA_HOURS`
  (24×7, plan B del ROADMAP). Por omisión: P1 = 4 h, P2 = 8 h, P3 = 24 h y P4 = 72 h.

El reloj se **pausa** mientras el incidente está `en_espera` (se espera al usuario o a un
tercero): al reanudar, la fecha objetivo se recorre lo que duró la pausa.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

DEFAULT_SLA_HOURS: dict[str, float] = {"P1": 4, "P2": 8, "P3": 24, "P4": 72}
DEFAULT_RESPONSE_MINUTES: dict[str, float] = {"P1": 15, "P2": 60, "P3": 240, "P4": 480}


class SlaSource(models.TextChoices):
    LOCAL = "local", "Calculado por Incidencias"
    EVENTS = "events", "Recibido de Eventos"


class ResponseState(models.TextChoices):
    """Estado del SLA de atención (campo `response_status` de la API)."""

    NONE = "sin_sla", "Sin SLA"
    PENDING = "pendiente", "Pendiente"
    OVERDUE = "vencida", "Vencida"
    MET = "cumplida", "Cumplida"
    MISSED = "incumplida", "Incumplida"


class SlaState(models.TextChoices):
    """Estado del SLA que ve el Service Desk (campo `sla_status` de la API)."""

    NONE = "sin_sla", "Sin SLA"
    ON_TIME = "en_tiempo", "En tiempo"
    AT_RISK = "por_vencer", "Por vencer"
    BREACHED = "vencido", "Vencido"
    PAUSED = "pausado", "Pausado"
    MET = "cumplido", "Cumplido"
    MISSED = "incumplido", "Incumplido"


def parse_sla_hours(raw: str | dict | None) -> dict[str, float]:
    """Lee `P1=4,P2=8,...`. Lo que falte o sea inválido usa el valor por omisión."""
    return _parse_table(raw, DEFAULT_SLA_HOURS)


def parse_response_minutes(raw: str | dict | None) -> dict[str, float]:
    return _parse_table(raw, DEFAULT_RESPONSE_MINUTES)


def _parse_table(raw, defaults: dict[str, float]) -> dict[str, float]:
    hours = dict(defaults)
    if isinstance(raw, dict):
        items = raw.items()
    else:
        items = (part.split("=", 1) for part in str(raw or "").split(",") if "=" in part)
    for key, value in items:
        key = str(key).strip().upper()
        if key not in hours:
            continue
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            continue
        if parsed > 0:
            hours[key] = parsed
    return hours


def sla_hours(priority: str) -> float:
    return parse_sla_hours(getattr(settings, "INCIDENT_SLA_HOURS", None))[priority]


def sla_window(priority: str) -> timedelta:
    return timedelta(hours=sla_hours(priority))


def local_due_at(start: datetime, priority: str, paused_seconds: int = 0) -> datetime:
    """Inicio + horas de la prioridad + lo que el reloj estuvo en pausa."""
    return start + sla_window(priority) + timedelta(seconds=paused_seconds)


def response_due_at(start: datetime, priority: str) -> datetime:
    minutes = parse_response_minutes(getattr(settings, "INCIDENT_SLA_RESPONSE_MINUTES", None))
    return start + timedelta(minutes=minutes[priority])


def response_state(incident, now: datetime | None = None) -> str:
    """Estado del SLA de atención: se cumple con la primera respuesta (`responded_at`)."""
    if incident.response_due_at is None:
        return ResponseState.NONE
    if incident.responded_at is not None:
        if incident.responded_at <= incident.response_due_at:
            return ResponseState.MET
        return ResponseState.MISSED
    now = now or timezone.now()
    return ResponseState.OVERDUE if now >= incident.response_due_at else ResponseState.PENDING


def warning_threshold(priority: str) -> timedelta:
    """Margen antes del vencimiento en el que el SLA pasa a «por vencer»."""
    percent = getattr(settings, "INCIDENT_SLA_WARNING_PERCENT", 25)
    return sla_window(priority) * (max(0, min(int(percent), 100)) / 100)


def sla_state(incident, now: datetime | None = None) -> str:
    """Estado del SLA de un incidente en este momento."""
    from .models import FINAL_STATUSES, Status

    if incident.sla_due_at is None:
        return SlaState.NONE
    now = now or timezone.now()
    if incident.resolved_at is not None and incident.status in (Status.RESOLVED, Status.CLOSED):
        return SlaState.MET if incident.resolved_at <= incident.sla_due_at else SlaState.MISSED
    if incident.status in FINAL_STATUSES:
        return SlaState.NONE
    if incident.sla_paused_at is not None:
        return SlaState.PAUSED
    if now >= incident.sla_due_at:
        return SlaState.BREACHED
    if incident.sla_due_at - now <= warning_threshold(incident.priority):
        return SlaState.AT_RISK
    return SlaState.ON_TIME
