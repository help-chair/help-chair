import json
from datetime import datetime
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

FALLBACK_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["id", "type", "version", "origin", "timestamp", "occurred_at", "payload"],
    "additionalProperties": False,
    "properties": {
        "id": {"type": "string", "format": "uuid"},
        "type": {"const": "incident.observed"},
        "version": {"const": 1},
        "origin": {"const": "incidents"},
        "timestamp": {"type": "string", "format": "date-time"},
        "occurred_at": {"type": "string", "format": "date-time"},
        "correlation_id": {"type": ["string", "null"], "format": "uuid"},
        "payload": {
            "type": "object",
            "required": ["company_ref", "incident_ref", "created_at", "affected_service"],
            "additionalProperties": False,
            "properties": {
                "company_ref": {"type": "string", "minLength": 1, "maxLength": 64},
                "incident_ref": {
                    "type": "string",
                    "pattern": "^[1-9][0-9]{0,18}$",
                    "maxLength": 64,
                },
                "created_at": {"type": "string", "format": "date-time"},
                "affected_service": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 100,
                },
                "source_event_id": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 64,
                },
            },
        },
    },
}

FORMATS = FormatChecker()


# Copias de contracts/messages/ dentro del servicio: la imagen solo incluye services/incidents.
# tests/test_contract_copies.py comprueba que sigan idénticas a las del repositorio.
SCHEMAS_DIR = Path(__file__).resolve().parent / "schemas"
ENVELOPE_PATH = SCHEMAS_DIR / "event-envelope.json"
OBSERVED_PATH = SCHEMAS_DIR / "incident-observed.v1.schema.json"


def contract_schema():
    if OBSERVED_PATH.is_file():
        return json.loads(OBSERVED_PATH.read_text(encoding="utf-8"))
    return FALLBACK_SCHEMA


def validate_observed_message(message):
    schema = contract_schema()
    if "$ref" in json.dumps(schema):
        envelope_path = ENVELOPE_PATH
        if envelope_path.is_file():
            envelope = json.loads(envelope_path.read_text(encoding="utf-8"))
            registry = Registry().with_resource(envelope["$id"], Resource.from_contents(envelope))
            validator = Draft202012Validator(schema, registry=registry, format_checker=FORMATS)
        else:
            validator = Draft202012Validator(FALLBACK_SCHEMA, format_checker=FORMATS)
    else:
        validator = Draft202012Validator(schema, format_checker=FORMATS)

    errors = list(validator.iter_errors(message))
    if errors:
        return sorted(
            {"/".join(str(part) for part in error.absolute_schema_path) for error in errors}
        )

    payload = message["payload"]
    for key in ("company_ref", "incident_ref", "affected_service", "source_event_id"):
        if key in payload and payload[key] != payload[key].strip():
            return [f"payload.{key}:surrounding-whitespace"]
    if int(payload["incident_ref"]) > 2**63 - 1:
        return ["payload.incident_ref:int64-range"]
    created = datetime.fromisoformat(payload["created_at"].replace("Z", "+00:00"))
    occurred = datetime.fromisoformat(message["occurred_at"].replace("Z", "+00:00"))
    published = datetime.fromisoformat(message["timestamp"].replace("Z", "+00:00"))
    if occurred != created:
        return ["occurred_at:must-equal-created_at"]
    if published < occurred:
        return ["timestamp:before-occurred_at"]
    return []
