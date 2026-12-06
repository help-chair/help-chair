"""Primera mitad del patrón *outbox*: dejar el mensaje escrito junto al incidente.

El perfil del mensaje está en contracts/messages/incidents-problems/ (issue #36):
sobre común + payload con company_ref, incident_ref, created_at, affected_service y,
si existe, source_event_id. Aquí solo se arma y se guarda; publicar es trabajo de `relay`.
"""

import json
import logging
from datetime import UTC, datetime

from django.conf import settings
from django.utils import timezone

from ..models import Incident, OutboxMessage

logger = logging.getLogger(__name__)

OBSERVED = "incident.observed"
VERSION = 1
ORIGIN = "incidents"
MAX_COMPANY_REF = 64
MAX_SOURCE_EVENT_ID = 64


def format_utc(value: datetime) -> str:
    """UTC con `T` y `Z` y seis decimales, como pide el contrato."""
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def build_payload(incident: Incident, company_ref: str) -> dict | None:
    """Payload `incident.observed` v1, o None si el incidente no puede describirse.

    No se inventan datos: sin servicio afectado o sin empresa no hay mensaje válido.
    """
    service = (incident.affected_service or "").strip()
    company = (company_ref or "").strip()
    if not service or not company or len(company) > MAX_COMPANY_REF:
        return None
    payload = {
        "company_ref": company,
        "incident_ref": str(incident.pk),
        "created_at": format_utc(incident.created_at),
        "affected_service": service,
    }
    source_event_id = (incident.source_event_id or "").strip()
    if source_event_id and len(source_event_id) <= MAX_SOURCE_EVENT_ID:
        payload["source_event_id"] = source_event_id
    return payload


def enqueue_observed(incident: Incident) -> OutboxMessage | None:
    """Escribe el mensaje en el outbox. Llamar dentro de la transacción que crea el incidente."""
    payload = build_payload(incident, settings.COMPANY_REF)
    if payload is None:
        logger.warning(
            "incident_observed_skipped",
            extra={"incident_id": incident.pk, "reason": "missing-service-or-company"},
        )
        return None
    return OutboxMessage.objects.create(
        aggregate_id=incident.pk,
        message_type=OBSERVED,
        version=VERSION,
        subject=settings.OBSERVED_SUBJECT,
        payload=payload,
        occurred_at=incident.created_at,
    )


def envelope(message: OutboxMessage, *, published_at=None) -> dict:
    """Sobre común. `timestamp` es la primera publicación y se conserva en los reintentos."""
    if message.timestamp is None:
        message.timestamp = published_at or timezone.now()
        message.save(update_fields=["timestamp"])
    return {
        "id": str(message.id),
        "type": message.message_type,
        "version": message.version,
        "origin": ORIGIN,
        "timestamp": format_utc(message.timestamp),
        "occurred_at": format_utc(message.occurred_at),
        "correlation_id": str(message.correlation_id) if message.correlation_id else None,
        "payload": message.payload,
    }


def encode(document: dict) -> bytes:
    return json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
