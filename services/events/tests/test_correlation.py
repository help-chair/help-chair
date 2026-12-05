import json
import logging
from io import StringIO
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from django.utils import timezone

from config.correlation import correlation_id_context
from config.logging import JsonFormatter
from core import views as health_views
from events.models import MatchKind, OutboxMessage, OutboxStatus
from events.outbox.messages import enqueue, envelope
from events.services import register_event, registration

pytestmark = pytest.mark.django_db

EVENT_DATA = {
    "origin": "SYSTEM",
    "title": "CPU alta",
    "message": "90 %",
    "payload": {"severity": "warning", "host": "demo-1"},
}


@pytest.fixture
def registration_logs():
    logger = logging.getLogger("events.services.registration")
    stream = StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    old_level = logger.level
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    try:
        yield stream
    finally:
        logger.removeHandler(handler)
        logger.setLevel(old_level)
        handler.close()


def _post_event(client, data=EVENT_DATA, correlation_id=None):
    headers = {"HTTP_X_CORRELATION_ID": correlation_id} if correlation_id is not None else {}
    return client.post("/api/v1/events", data, format="json", **headers)


def _json_logs(stream):
    return [json.loads(line) for line in stream.getvalue().splitlines()]


def test_valid_correlation_id_reaches_response_log_and_outbox(client, registration_logs):
    requested_id = str(uuid4()).upper()
    expected_id = str(UUID(requested_id))

    response = _post_event(client, correlation_id=requested_id)

    assert response.status_code == 201
    assert response["X-Correlation-ID"] == expected_id
    event_id = response.json()["id"]
    messages = OutboxMessage.objects.filter(aggregate_id=event_id)
    assert messages.exists()
    for message in messages:
        assert message.correlation_id == UUID(expected_id)
        assert envelope(message)["correlation_id"] == expected_id

    log = _json_logs(registration_logs)[-1]
    assert log["correlation_id"] == expected_id
    assert log["event_id"] == event_id
    assert log["event_type"] == response.json()["event_type"]
    assert log["result"] == "created"
    assert correlation_id_context.get() is None


@pytest.mark.parametrize(
    "incoming_id",
    [None, "", "not-a-uuid", "x" * 100],
    ids=["missing", "empty", "invalid", "too-long"],
)
def test_missing_or_invalid_correlation_id_is_generated_and_propagated(
    client, registration_logs, incoming_id
):
    response = _post_event(client, correlation_id=incoming_id)

    assert response.status_code == 201
    generated_id = UUID(response["X-Correlation-ID"])
    event_id = response.json()["id"]
    messages = OutboxMessage.objects.filter(aggregate_id=event_id)
    assert messages.exists()
    assert {message.correlation_id for message in messages} == {generated_id}
    assert {envelope(message)["correlation_id"] for message in messages} == {str(generated_id)}

    log = _json_logs(registration_logs)[-1]
    assert log["correlation_id"] == str(generated_id)
    assert log["event_id"] == event_id
    assert correlation_id_context.get() is None


def test_registration_logs_fingerprint_duplicate(registration_logs, client):
    first = _post_event(client)
    duplicate = _post_event(client)

    assert first.status_code == 201
    assert duplicate.status_code == 200
    log = _json_logs(registration_logs)[-1]
    assert log["event_id"] == first.json()["id"]
    assert log["event_type"] == first.json()["event_type"]
    assert log["result"] == "duplicate"
    assert log["correlation_id"] == duplicate["X-Correlation-ID"]


def test_registration_logs_ingestion_key_duplicate(registration_logs):
    data = {**EVENT_DATA, "ingestion_key": "idempotency-key-1"}
    event, created = register_event(data)
    duplicate, created_again = register_event(data)

    assert created is True
    assert created_again is False
    assert duplicate.pk == event.pk
    logs = _json_logs(registration_logs)
    assert logs[-1]["event_id"] == str(event.pk)
    assert logs[-1]["event_type"] == event.event_type
    assert logs[-1]["result"] == "duplicate"


def test_registration_logs_duplicate_after_insert_race(monkeypatch, registration_logs):
    original_event, created = register_event(EVENT_DATA)
    assert created is True

    real_find = registration.find_open_event_by_fingerprint
    calls = {"count": 0}

    def find_open_event(fingerprint):
        calls["count"] += 1
        return None if calls["count"] == 1 else real_find(fingerprint)

    monkeypatch.setattr(registration, "find_open_event_by_fingerprint", find_open_event)
    duplicate, created_again = register_event(EVENT_DATA)

    assert created_again is False
    assert duplicate.pk == original_event.pk
    log = _json_logs(registration_logs)[-1]
    assert log["event_id"] == str(original_event.pk)
    assert log["event_type"] == original_event.event_type
    assert log["result"] == "duplicate"


def test_registration_logs_fuzzy_duplicate(monkeypatch, registration_logs):
    original_event, created = register_event(EVENT_DATA)
    assert created is True

    monkeypatch.setattr(registration, "find_open_event_by_fingerprint", lambda fingerprint: None)
    monkeypatch.setattr(
        registration,
        "find_fuzzy_match",
        lambda **kwargs: SimpleNamespace(
            event=original_event,
            kind=MatchKind.FUZZY,
            similarity=0.99,
        ),
    )
    duplicate, created_again = register_event(EVENT_DATA)

    assert created_again is False
    assert duplicate.pk == original_event.pk
    log = _json_logs(registration_logs)[-1]
    assert log["event_id"] == str(original_event.pk)
    assert log["event_type"] == original_event.event_type
    assert log["result"] == "duplicate"


def test_registration_logs_automatic_r1_closure(registration_logs):
    data = {
        "origin": "SYSTEM",
        "event_type": "INFORMATION",
        "title": "Backup completed",
        "message": "Successful",
        "action_required": False,
    }

    event, created = register_event(data)

    assert created is True
    event.refresh_from_db()
    assert event.closure_code == "AUTO_LOGGED"
    log = _json_logs(registration_logs)[-1]
    assert log["event_id"] == str(event.pk)
    assert log["event_type"] == event.event_type
    assert log["result"] == "auto_closed"


def test_json_formatter_always_includes_correlation_id():
    record = logging.LogRecord("events.test", logging.INFO, __file__, 1, "test", (), None)

    payload = json.loads(JsonFormatter().format(record))

    assert "correlation_id" in payload
    assert payload["correlation_id"] is None


def test_outbox_messages_created_without_http_context_keep_null_correlation():
    register_event(EVENT_DATA)

    assert OutboxMessage.objects.filter(correlation_id__isnull=True).exists()


def test_enqueue_respects_explicit_correlation_id_and_null_override():
    active_id = str(uuid4())
    explicit_id = uuid4()
    token = correlation_id_context.set(active_id)
    try:
        explicit = enqueue(
            "event.test",
            subject="events.test",
            aggregate_id=uuid4(),
            payload={},
            correlation_id=explicit_id,
        )
        null_override = enqueue(
            "event.test",
            subject="events.test",
            aggregate_id=uuid4(),
            payload={},
            correlation_id=None,
        )
    finally:
        correlation_id_context.reset(token)

    assert explicit.correlation_id == explicit_id
    assert null_override.correlation_id is None


def test_ready_counts_only_pending_outbox_messages(client):
    for status in (OutboxStatus.PENDING, OutboxStatus.PUBLISHED, OutboxStatus.FAILED):
        OutboxMessage.objects.create(
            aggregate_id=uuid4(),
            message_type="event.state_changed",
            subject="events.state_changed",
            payload={},
            occurred_at=timezone.now(),
            status=status,
        )

    response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "database": "up",
        "outbox_pending": 1,
    }


def test_ready_remains_healthy_when_outbox_count_fails(client, monkeypatch):
    def fail_count(*args, **kwargs):
        raise RuntimeError("outbox unavailable")

    monkeypatch.setattr(health_views.OutboxMessage.objects, "filter", fail_count)

    response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "database": "up",
        "outbox_pending": None,
    }
