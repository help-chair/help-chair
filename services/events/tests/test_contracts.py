"""Valida los contratos v1.1 de Eventos y el sobre común de mensajes (JSON Schema)."""

import copy
import json
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator, FormatChecker
from openapi_spec_validator import validate

CONTRACTS = Path(__file__).resolve().parents[3] / "contracts"
OPENAPI = CONTRACTS / "events" / "openapi.yaml"
ENVELOPE = CONTRACTS / "messages" / "event-envelope.json"

pytestmark = pytest.mark.skipif(
    not (OPENAPI.exists() and ENVELOPE.exists()),
    reason="contracts/ no está disponible (checkout parcial)",
)

HTTP_METHODS = {"get", "post", "put", "patch", "delete"}


@pytest.fixture(scope="module")
def openapi() -> dict:
    return yaml.safe_load(OPENAPI.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def envelope_schema() -> dict:
    return json.loads(ENVELOPE.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def envelope_validator(envelope_schema) -> Draft202012Validator:
    return Draft202012Validator(envelope_schema, format_checker=FormatChecker())


def _find_nullable_with_allof(node, path="#"):
    """Busca `allOf` + `nullable: true` en el mismo nivel: en OpenAPI 3.0 no admite null."""
    if isinstance(node, dict):
        if node.get("nullable") is True and "allOf" in node:
            yield path
        for key, value in node.items():
            yield from _find_nullable_with_allof(value, f"{path}/{key}")
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _find_nullable_with_allof(value, f"{path}/{index}")


def test_openapi_is_valid(openapi):
    validate(openapi)  # lanza una excepción con el detalle si hay errores


def test_operation_ids_are_unique(openapi):
    ids = [
        op["operationId"]
        for item in openapi["paths"].values()
        for method, op in item.items()
        if method in HTTP_METHODS
    ]
    assert len(ids) == len(set(ids))


def test_openapi_declares_events_v1_1(openapi):
    assert openapi["info"]["version"] == "1.2.0"
    assert openapi["info"]["title"] == "Help-Chair Events Service API (Contrato v1.2)"
    assert "1.2" in openapi["info"]["description"]
    assert openapi["servers"] == [
        {"url": "/api/events/v1", "description": "API Gateway (externo)"},
        {"url": "/api/v1", "description": "Servicio directo (interno)"},
    ]

    paths = openapi["paths"]
    assert set(paths) == {
        "/events",
        "/events/{id}",
        "/events/{id}/transitions",
        "/events/{id}/history",
        "/events/{id}/kb-survey",
        "/events/notifications",
        "/events/notifications/{id}",
        "/services",
        "/services/{id}",
        "/priority-matrix",
        "/priority-matrix/{impact}/{urgency}",
        "/sla-policies",
        "/sla-policies/{id}",
        "/recurrence-policies",
        "/recurrence-policies/{id}",
    }
    assert {"get", "post"} <= set(paths["/events"])
    assert {"get", "patch"} == set(paths["/events/{id}"])
    assert {"get", "post"} == set(paths["/services"])
    assert {"get", "put", "patch", "delete"} == set(paths["/services/{id}"])
    assert {"get"} == set(paths["/priority-matrix"])
    assert {"put"} == set(paths["/priority-matrix/{impact}/{urgency}"])
    assert {"get", "post"} == set(paths["/sla-policies"])
    assert {"get", "patch", "delete"} == set(paths["/sla-policies/{id}"])
    assert {"get", "post"} == set(paths["/recurrence-policies"])
    assert {"get", "patch", "delete"} == set(paths["/recurrence-policies/{id}"])


def test_openapi_declares_gateway_security(openapi):
    security_schemes = openapi["components"]["securitySchemes"]
    assert security_schemes["bearerAuth"] == {
        "type": "http",
        "scheme": "bearer",
        "bearerFormat": "JWT",
    }
    assert security_schemes["apiKeyAuth"] == {
        "type": "apiKey",
        "in": "header",
        "name": "X-API-Key",
    }

    expected_security = {
        ("/events", "get"): [],
        ("/events", "post"): [{"bearerAuth": []}, {}],
        ("/events/{id}", "get"): [],
        ("/events/{id}", "patch"): [{"bearerAuth": []}],
        ("/events/{id}/history", "get"): [],
        ("/events/{id}/kb-survey", "post"): [{"bearerAuth": []}],
        ("/events/{id}/transitions", "get"): [],
        ("/events/{id}/transitions", "post"): [{"bearerAuth": []}],
        ("/events/notifications", "get"): [{"bearerAuth": []}],
        ("/events/notifications/{id}", "patch"): [{"bearerAuth": []}],
        ("/services", "get"): [{"bearerAuth": []}],
        ("/services", "post"): [{"bearerAuth": []}],
        ("/services/{id}", "get"): [{"bearerAuth": []}],
        ("/services/{id}", "put"): [{"bearerAuth": []}],
        ("/services/{id}", "patch"): [{"bearerAuth": []}],
        ("/services/{id}", "delete"): [{"bearerAuth": []}],
        ("/priority-matrix", "get"): [{"bearerAuth": []}],
        ("/priority-matrix/{impact}/{urgency}", "put"): [{"bearerAuth": []}],
    }
    for (path, method), security in expected_security.items():
        assert openapi["paths"][path][method]["security"] == security


def test_openapi_has_no_nullable_combined_with_allof(openapi):
    """Prism y los validadores rechazan null ahí (cabecera sl-violations); usa un enum con null."""
    assert list(_find_nullable_with_allof(openapi)) == []


def test_envelope_is_a_valid_json_schema(envelope_schema):
    Draft202012Validator.check_schema(envelope_schema)


def test_envelope_requires_the_agreed_fields(envelope_schema):
    required = set(envelope_schema["required"])
    assert {"id", "type", "origin", "timestamp", "version", "payload"} <= required


def test_envelope_examples_are_valid(envelope_schema, envelope_validator):
    for example in envelope_schema["examples"]:
        assert list(envelope_validator.iter_errors(example)) == []


def test_threshold_reached_envelope_conforms_and_rejects_additional_fields(
    envelope_schema, envelope_validator
):
    message = next(
        example
        for example in envelope_schema["examples"]
        if example["type"] == "event.threshold_reached"
    )
    assert list(envelope_validator.iter_errors(message)) == []

    invalid_payload = copy.deepcopy(message)
    invalid_payload["payload"]["unexpected"] = True
    assert list(envelope_validator.iter_errors(invalid_payload))

    invalid_envelope = copy.deepcopy(message)
    invalid_envelope["unexpected"] = True
    assert list(envelope_validator.iter_errors(invalid_envelope))


@pytest.mark.parametrize(
    ("case", "change"),
    [
        (
            "LOG_ONLY destination never leaves Events",
            lambda m: m["payload"].update(destination="LOG_ONLY"),
        ),
        ("rule code outside R1-R9", lambda m: m["payload"].update(rule_code="R10")),
        ("fingerprint is not a SHA-256", lambda m: m["payload"].update(fingerprint="abc")),
        ("missing occurred_at", lambda m: m.pop("occurred_at")),
        ("unknown field in the envelope", lambda m: m.update(extra=1)),
        ("event.routed is only published by events", lambda m: m.update(origin="access")),
        ("nonexistent priority", lambda m: m["payload"].update(priority="URGENT")),
        ("malformed type", lambda m: m.update(type="EventRouted")),
    ],
)
def test_envelope_rejects_invalid_messages(envelope_schema, envelope_validator, case, change):
    message = copy.deepcopy(envelope_schema["examples"][0])
    change(message)
    assert list(envelope_validator.iter_errors(message)), case
