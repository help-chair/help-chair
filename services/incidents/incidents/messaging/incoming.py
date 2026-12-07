import hashlib
import json
import uuid
from datetime import datetime
from functools import lru_cache

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

from incidents.sla import SlaSource

from .contract import ENVELOPE_PATH
from .service import create_incident

FORMATS = FormatChecker()
IMPACT = {"HIGH": "alto", "MEDIUM": "medio", "LOW": "bajo"}
URGENCY = {"HIGH": "alta", "MEDIUM": "media", "LOW": "baja"}
# R6: Eventos lo clasificó como incidente. R9: ninguna regla coincidió y se manda a triage manual.
ACCEPTED_RULES = {"R6", "R9"}
MANUAL_TRIAGE_PREFIX = (
    "[TRIAGE MANUAL · regla 9] Ninguna regla de destino coincidió; revisar y clasificar.\n\n"
)


class InvalidEventMessage(ValueError):
    pass


@lru_cache(maxsize=1)
def event_validator():
    envelope_path = ENVELOPE_PATH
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
    rule_code = payload.get("rule_code")
    if payload.get("destination") != "INCIDENTS" or rule_code not in ACCEPTED_RULES:
        raise InvalidEventMessage("event-not-routed-to-incidents")
    if not payload.get("title") or not payload.get("message"):
        raise InvalidEventMessage("required-event-text-missing")

    event_id = payload["event_id"]
    description = payload["message"]
    if rule_code == "R9":
        description = MANUAL_TRIAGE_PREFIX + description

    incident_data = {
        "title": payload["title"][:200],
        "description": description,
        "impact": IMPACT.get(payload.get("impact"), "medio"),
        "urgency": URGENCY.get(payload.get("urgency"), "media"),
        "reported_by": (payload.get("reporter_ref") or "events-service")[:64],
        # Sin servicio el incidente se registra igual; solo no se observa hacia Problemas
        # (contracts/messages/incidents-problems: no se inventa un servicio).
        "affected_service": (payload.get("service_code") or "")[:100],
        "source_event_id": str(event_id),
    }
    if due := _parse_datetime(payload.get("resolution_due_at")):
        # SLA calculado por Eventos con la política del servicio (D-11).
        incident_data["sla_due_at"] = due
        incident_data["sla_source"] = SlaSource.EVENTS
        if response := _parse_datetime(payload.get("response_due_at")):
            incident_data["response_due_at"] = response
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


def _parse_datetime(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None
