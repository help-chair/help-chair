import json

import pytest
from django.test import Client, override_settings
from rest_framework.test import APIClient

from config.settings import validate_production_hosts

MAX_BODY_BYTES = 262144
MAX_PAYLOAD_BYTES = 65536
MAX_MESSAGE_LENGTH = 10000


@pytest.fixture
def api_client():
    return APIClient()


def _event_body():
    return {
        "origin": "USER",
        "title": "Prueba de límites",
        "message": "Mensaje",
    }


def _assert_error_response(response, status_code):
    assert response.status_code == status_code
    assert response.headers["Content-Type"].startswith("application/json")
    body = response.json()
    assert isinstance(body.get("code"), str)
    assert isinstance(body.get("detail"), str)
    content = response.content.decode()
    assert "Traceback" not in content
    assert ".py" not in content


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("body_size", "status_code"), [(MAX_BODY_BYTES, 201), (MAX_BODY_BYTES + 1, 413)]
)
@override_settings(DEBUG=False)
def test_http_body_size_limit(api_client, body_size, status_code):
    body = json.dumps(_event_body()).encode("utf-8")
    body += b" " * (body_size - len(body))

    response = api_client.generic("POST", "/api/v1/events", body, content_type="application/json")

    if status_code == 413:
        _assert_error_response(response, status_code)
        assert response.json()["code"] == "request_too_large"
    else:
        assert response.status_code == status_code


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("payload_length", "expected_payload_size", "status_code"),
    [
        (MAX_PAYLOAD_BYTES - 13, MAX_PAYLOAD_BYTES, 201),
        (MAX_PAYLOAD_BYTES - 12, MAX_PAYLOAD_BYTES + 1, 422),
    ],
)
def test_payload_json_byte_limit(api_client, payload_length, expected_payload_size, status_code):
    payload = {"value": "a" * payload_length}
    assert len(json.dumps(payload, ensure_ascii=False).encode("utf-8")) == expected_payload_size

    response = api_client.post(
        "/api/v1/events",
        {**_event_body(), "payload": payload},
        format="json",
    )

    if status_code == 422:
        _assert_error_response(response, status_code)
        assert response.json()["code"] == "validation_error"
        assert "payload" in response.json()["fields"]
    else:
        assert response.status_code == status_code


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("message_length", "status_code"),
    [(MAX_MESSAGE_LENGTH, 201), (MAX_MESSAGE_LENGTH + 1, 422)],
)
def test_message_character_limit(api_client, message_length, status_code):
    response = api_client.post(
        "/api/v1/events",
        {**_event_body(), "message": "a" * message_length},
        format="json",
    )

    if status_code == 422:
        _assert_error_response(response, status_code)
        assert response.json()["code"] == "validation_error"
        assert "message" in response.json()["fields"]
    else:
        assert response.status_code == status_code


@pytest.mark.parametrize(
    ("method", "path", "body", "content_type", "status_code", "code"),
    [
        ("get", "/api/v1/events/not-a-uuid", None, None, 404, "not_found"),
        ("get", "/api/v1/services/not-an-integer", None, None, 404, "not_found"),
        ("get", "/api/events/v1/events/not-a-uuid", None, None, 404, "not_found"),
        ("post_raw", "/api/v1/events", b"{", "application/json", 400, "parse_error"),
        ("delete", "/api/v1/events", None, None, 405, "method_not_allowed"),
        ("post_raw", "/api/v1/events", b"event", "text/plain", 415, "unsupported_media_type"),
    ],
)
@override_settings(DEBUG=True)
def test_api_errors_use_error_json(api_client, method, path, body, content_type, status_code, code):
    if method == "post_raw":
        response = api_client.generic("POST", path, body, content_type=content_type)
    else:
        response = getattr(api_client, method)(path)

    _assert_error_response(response, status_code)
    assert response.json()["code"] == code


@pytest.mark.parametrize("debug", [False, True])
def test_invalid_uuid_route_is_json_in_all_debug_modes(api_client, debug):
    with override_settings(DEBUG=debug):
        response = api_client.get("/api/v1/events/not-a-uuid")

    _assert_error_response(response, 404)
    assert response.json()["code"] == "not_found"


@override_settings(ROOT_URLCONF="tests.error_urls", DEBUG=False)
def test_django_request_data_too_big_maps_to_413():
    client = Client()

    response = client.get("/api/v1/test-too-large")

    _assert_error_response(response, 413)
    assert response.json()["code"] == "request_too_large"


@pytest.mark.parametrize("debug", [False, True])
def test_unhandled_api_error_is_generic_json_without_traceback(debug):
    client = Client()
    client.raise_request_exception = False

    with override_settings(ROOT_URLCONF="tests.error_urls", DEBUG=debug):
        response = client.get("/api/v1/test-error")

    _assert_error_response(response, 500)
    assert response.json() == {
        "code": "internal_error",
        "detail": "Error interno del servidor.",
    }
    assert b"sensitive internal exception" not in response.content


@pytest.mark.parametrize(
    "allowed_hosts",
    [[], ["*"], ["events.helpchair.local", "*"]],
)
def test_production_hosts_reject_empty_or_wildcard(allowed_hosts):
    from django.core.exceptions import ImproperlyConfigured

    with pytest.raises(ImproperlyConfigured):
        validate_production_hosts(False, allowed_hosts)


def test_production_hosts_accept_explicit_host():
    validate_production_hosts(False, ["events.helpchair.local"])


def test_development_can_use_wildcard_hosts():
    validate_production_hosts(True, ["*"])
