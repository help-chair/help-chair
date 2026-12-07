import json
import logging

from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.utils import timezone

from .contract import validate_observed_message
from .models import OutboxMessage, OutboxStatus

logger = logging.getLogger(__name__)

OBSERVED_TYPE = "incident.observed"


class OutboxContractError(ValueError):
    pass


def iso(value):
    if timezone.is_naive(value):
        value = timezone.make_aware(value, timezone.utc)
    return value.isoformat().replace("+00:00", "Z")


def json_safe(value):
    return json.loads(json.dumps(value, cls=DjangoJSONEncoder))


def observed_payload(incident):
    if not incident.affected_service:
        return None
    payload = {
        "company_ref": settings.EMPRESA_ID,
        "incident_ref": str(incident.pk),
        "created_at": iso(incident.created_at),
        "affected_service": incident.affected_service,
    }
    if incident.source_event_id:
        payload["source_event_id"] = incident.source_event_id
    return payload


def envelope(message, published_at=None):
    return {
        "id": str(message.id),
        "type": message.message_type,
        "version": message.version,
        "origin": message.origin,
        "timestamp": iso(published_at or message.timestamp),
        "occurred_at": iso(message.occurred_at),
        "correlation_id": (str(message.correlation_id) if message.correlation_id else None),
        "payload": message.payload,
    }


def enqueue_observed(incident, correlation_id=None):
    payload = observed_payload(incident)
    if payload is None:
        logger.warning(
            "incident_observation_skipped",
            extra={"incident_id": incident.pk, "reason": "affected_service-empty"},
        )
        return None

    occurred_at = incident.created_at
    message, created = OutboxMessage.objects.get_or_create(
        aggregate_id=str(incident.pk),
        message_type=OBSERVED_TYPE,
        defaults={
            "subject": settings.INCIDENT_OUTBOX_SUBJECT,
            "origin": "incidents",
            "version": 1,
            "timestamp": timezone.now(),
            "occurred_at": occurred_at,
            "correlation_id": correlation_id,
            "payload": json_safe(payload),
            "status": OutboxStatus.PENDING,
        },
    )
    if not created:
        return message

    envelope_message = envelope(message)
    errors = validate_observed_message(envelope_message)
    if errors:
        logger.error(
            "incident_observation_contract_invalid",
            extra={"incident_id": incident.pk, "errors": errors},
        )
        raise OutboxContractError("El mensaje incident.observed no cumple el contrato.")
    return message
