import hashlib
import json
import uuid
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

from .service import create_incident

FORMATS = FormatChecker()
IMPACT = {"HIGH": "alto", "MEDIUM": "medio", "LOW": "bajo"}
URGENCY = {"HIGH": "alta", "MEDIUM": "media", "LOW": "baja"}


class InvalidEventMessage(ValueError):
    pass


def event_validator():
    envelope_path = Path(__file__).resolve().parents[4] / "contracts/messages/event-envelope.json"
    if not envelope_path.is_file():
        raise InvalidEventMessage("event-envelope-not-found")
    envelope = json.loads(envelope_path.read_text(encoding="utf-8"))
    registry = Registry().with_resource(envelope["$id"], Resource.from_contents(envelope))
    return Draft202012Validator(
        envelope,
        registry=registry,
        format_checker=FORMATS,
    )


def process_event_message(message):
    if not isinstance(message, dict):
        raise InvalidEventMessage("invalid-envelope")

    errors = list(event_validator().iter_errors(message))
    if errors:
        raise InvalidEventMessage("invalid-envelope")

    if (
        message.get("type") != "event.routed"
        or message.get("version") != 1
        or message.get("origin") != "events"
    ):
        raise InvalidEventMessage("unsupported-profile")

    payload = message["payload"]
    if payload.get("destination") != "INCIDENTS" or payload.get("rule_code") != "R6":
        raise InvalidEventMessage("event-not-routed-to-incidents")
    if not payload.get("title") or not payload.get("message"):
        raise InvalidEventMessage("required-event-text-missing")

    event_id = payload["event_id"]
    service_code = payload.get("service_code")
    if not service_code:
        raise InvalidEventMessage("affected-service-required")

    incident_data = {
        "title": payload["title"][:200],
        "description": payload["message"],
        "impact": IMPACT.get(payload.get("impact"), "medio"),
        "urgency": URGENCY.get(payload.get("urgency"), "media"),
        "reported_by": payload.get("reporter_ref") or "events-service",
        "affected_service": service_code,
        "source_event_id": str(event_id),
    }
    try:
        uuid.UUID(str(message["id"]))
    except (ValueError, AttributeError, TypeError):
        raise InvalidEventMessage("invalid-message-id") from None
    payload_hash = hashlib.sha256(
        json.dumps(message, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
            "utf-8"
        )
    ).hexdigest()
    incident, duplicate = create_incident(
        incident_data,
        idempotency_key=message["id"],
        processed_payload_hash=payload_hash,
    )
    return incident, duplicate
