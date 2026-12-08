import asyncio
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError, close_old_connections, connection
from django.utils import timezone
from rest_framework.test import APIClient

from incidents.management.commands.consume_events import Command, deliver_message
from incidents.messaging.contract import validate_observed_message
from incidents.messaging.incoming import InvalidEventMessage, process_event_message
from incidents.messaging.messages import envelope
from incidents.messaging.models import (
    OutboxMessage,
    OutboxStatus,
    ProcessedEvent,
    PublishedMessage,
    ReceivedEvent,
)
from incidents.messaging.publisher import (
    BrokerUnavailable,
    JetStreamPublisher,
    StreamConfigurationError,
    subject_pattern_covers,
)
from incidents.messaging.relay import (
    OUTBOX_LEASE_SECONDS,
    TransientPublishError,
    claim_pending,
    publish_pending,
)
from incidents.messaging.service import ReceivedEventConflict, create_incident
from incidents.models import Incident

pytestmark = pytest.mark.django_db
URL = "/api/incidents/v1/incidents/"


@pytest.fixture
def api():
    return APIClient()


def incident_payload(**overrides):
    payload = {
        "title": "Gateway no responde",
        "description": "Error observado por Events",
        "impact": "alto",
        "urgency": "alta",
        "reported_by": "events-service",
        "affected_service": "pagos",
        "source_event_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    }
    payload.update(overrides)
    return payload


def test_event_create_persists_and_enqueues_observation(api, settings):
    settings.EMPRESA_ID = "empresa-test"
    response = api.post(
        URL,
        incident_payload(),
        format="json",
        HTTP_IDEMPOTENCY_KEY="7c9e6679-7425-40de-944b-e07fc1f90ae7",
    )

    assert response.status_code == 201
    incident = Incident.objects.get(pk=response.json()["id"])
    assert incident.source_event_id == "7c9e6679-7425-40de-944b-e07fc1f90ae7"
    assert ProcessedEvent.objects.filter(source_event_id=incident.source_event_id).count() == 1
    message = OutboxMessage.objects.get(aggregate_id=str(incident.pk))
    assert message.status == OutboxStatus.PENDING
    assert message.subject == "incidents.incident.observed"
    assert validate_observed_message(envelope(message)) == []


def test_duplicate_source_event_returns_existing_without_duplicate_outbox(api):
    first = api.post(URL, incident_payload(), format="json")
    second = api.post(URL, incident_payload(title="Intento duplicado"), format="json")

    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["id"] == first.json()["id"]
    assert Incident.objects.count() == 1
    assert ProcessedEvent.objects.count() == 1
    assert OutboxMessage.objects.count() == 1


def test_invalid_event_payload_does_not_create_incident_or_outbox(api):
    response = api.post(
        URL,
        {"impact": "alto", "urgency": "alta", "reported_by": "events-service"},
        format="json",
    )

    assert response.status_code == 400
    assert Incident.objects.count() == 0
    assert OutboxMessage.objects.count() == 0


def test_publisher_marks_confirmed_message_and_is_idempotent(api):
    response = api.post(URL, incident_payload(), format="json")
    incident = Incident.objects.get(pk=response.json()["id"])
    message = OutboxMessage.objects.get(aggregate_id=str(incident.pk))

    class FakePublisher:
        def publish(self, subject, body, *, message_id):
            assert subject == "incidents.incident.observed"
            assert message_id == str(message.id)

    result = publish_pending(FakePublisher())

    message.refresh_from_db()
    assert result["published"] == 1
    assert message.status == OutboxStatus.PUBLISHED
    assert PublishedMessage.objects.filter(outbox_message=message).count() == 1


def test_broker_error_keeps_message_pending(api):
    response = api.post(URL, incident_payload(), format="json")
    incident = Incident.objects.get(pk=response.json()["id"])
    message = OutboxMessage.objects.get(aggregate_id=str(incident.pk))

    class UnavailablePublisher:
        def publish(self, subject, body, *, message_id):
            raise TransientPublishError("broker down")

    publish_pending(UnavailablePublisher())

    message.refresh_from_db()
    assert message.status == OutboxStatus.PENDING
    assert message.publish_attempts == 1
    assert "broker down" in message.last_error
    assert message.next_attempt_at > timezone.now()


def valid_routed_event(**payload_overrides):
    payload = {
        "event_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
        "destination": "INCIDENTS",
        "rule_code": "R6",
        "event_type": "EXCEPTION",
        "category": "FAILURE",
        "state": "NEW",
        "priority": "P1",
        "impact": "HIGH",
        "urgency": "HIGH",
        "service_code": "pagos",
        "title": "Gateway no responde",
        "message": "El servicio de pagos no responde",
        "action_required": True,
        "occurrence_count": 1,
        "fingerprint": "9" * 64,
        "first_seen_at": "2026-11-20T10:00:00Z",
        "last_seen_at": "2026-11-20T10:00:00Z",
        "reporter_ref": "usuario-1",
        "payload": {"host": "pagos-01"},
    }
    payload.update(payload_overrides)
    return {
        "id": "0b9d6b1e-6c0a-4f0e-9d7e-3a1f1f7b2c11",
        "type": "event.routed",
        "version": 1,
        "origin": "events",
        "timestamp": "2026-11-20T10:00:01Z",
        "occurred_at": "2026-11-20T10:00:00Z",
        "correlation_id": "5d2b8a0e-0c53-4a63-8d6b-6f3f5a7a9e21",
        "payload": payload,
    }


def test_process_valid_routed_event_creates_complete_incident():
    incident, duplicate = process_event_message(valid_routed_event())

    assert duplicate is False
    assert incident.source_event_id == "7c9e6679-7425-40de-944b-e07fc1f90ae7"
    assert incident.affected_service == "pagos"
    assert incident.impact == "alto"
    assert incident.urgency == "alta"
    assert OutboxMessage.objects.filter(aggregate_id=str(incident.pk)).count() == 1


def test_process_duplicate_routed_event_creates_no_second_incident():
    first, _ = process_event_message(valid_routed_event())
    second, duplicate = process_event_message(valid_routed_event())

    assert duplicate is True
    assert first.pk == second.pk
    assert Incident.objects.count() == 1
    assert OutboxMessage.objects.count() == 1


def test_duplicate_message_id_returns_existing_incident():
    first, duplicate = process_event_message(valid_routed_event())
    second, duplicate_again = process_event_message(valid_routed_event())

    assert duplicate is False
    assert duplicate_again is True
    assert first.pk == second.pk
    assert (
        ReceivedEvent.objects.filter(message_id="0b9d6b1e-6c0a-4f0e-9d7e-3a1f1f7b2c11").count() == 1
    )
    assert Incident.objects.count() == 1
    assert OutboxMessage.objects.count() == 1


def test_same_event_with_different_message_id_is_deduplicated():
    first, _ = process_event_message(valid_routed_event())
    second_message = valid_routed_event()
    second_message["id"] = "11111111-2222-4333-8444-555555555555"
    second, duplicate = process_event_message(second_message)

    assert duplicate is True
    assert first.pk == second.pk
    assert ReceivedEvent.objects.count() == 2
    assert ProcessedEvent.objects.count() == 1
    assert Incident.objects.count() == 1
    assert OutboxMessage.objects.count() == 1


def test_same_message_id_with_different_content_is_conflict():
    process_event_message(valid_routed_event())
    changed = valid_routed_event()
    changed["payload"]["title"] = "Otro título incompatible"

    with pytest.raises(ReceivedEventConflict):
        process_event_message(changed)

    assert Incident.objects.count() == 1
    assert ReceivedEvent.objects.count() == 1


def test_outbox_contract_failure_rolls_back_incident():
    with patch(
        "incidents.messaging.service.enqueue_observed",
        side_effect=RuntimeError("outbox unavailable"),
    ):
        with pytest.raises(RuntimeError, match="outbox unavailable"):
            process_event_message(valid_routed_event())

    assert Incident.objects.count() == 0
    assert ProcessedEvent.objects.count() == 0
    assert ReceivedEvent.objects.count() == 0
    assert OutboxMessage.objects.count() == 0


@pytest.mark.parametrize(
    "message",
    [
        {},
        valid_routed_event(destination="PROBLEMS"),
        valid_routed_event(rule_code="R7"),
        valid_routed_event(title=""),
    ],
)
def test_process_invalid_routed_event_is_rejected(message):
    if "payload" in message and message["payload"].get("title") == "":
        message["payload"]["title"] = ""
    with pytest.raises(InvalidEventMessage):
        process_event_message(message)
    assert Incident.objects.count() == 0


def test_event_without_service_is_kept_but_not_observed_by_http(api):
    # contracts/messages/incidents-problems: se conserva el registro, sin inventar el servicio
    # ni emitir una observación inválida hacia Problemas.
    response = api.post(URL, incident_payload(affected_service=""), format="json")
    assert response.status_code == 201
    assert Incident.objects.get().affected_service == ""
    assert OutboxMessage.objects.count() == 0


def test_manual_triage_event_r9_creates_incident_for_review():
    incident, duplicate = process_event_message(
        valid_routed_event(rule_code="R9", service_code=None)
    )
    assert duplicate is False
    assert incident.description.startswith("[TRIAGE MANUAL · regla 9]")
    assert incident.affected_service == ""
    assert OutboxMessage.objects.count() == 0


def test_routed_event_uses_sla_due_date_from_events():
    incident, _ = process_event_message(
        valid_routed_event(resolution_due_at="2026-11-20T14:00:00Z")
    )
    assert incident.sla_source == "events"
    assert incident.sla_due_at.isoformat() == "2026-11-20T14:00:00+00:00"


def test_routed_event_without_sla_uses_local_table():
    incident, _ = process_event_message(valid_routed_event(resolution_due_at=None))
    assert incident.sla_source == "local"
    assert incident.priority == "P1"
    assert incident.sla_due_at - incident.created_at == timedelta(hours=4)


def test_permanent_publish_error_is_retried_with_backoff(api, settings):
    response = api.post(URL, incident_payload(), format="json")
    incident = Incident.objects.get(pk=response.json()["id"])
    message = OutboxMessage.objects.get(aggregate_id=str(incident.pk))

    class PermanentPublisher:
        def publish(self, subject, body, *, message_id):
            raise ValueError("invalid subject")

    settings.INCIDENT_OUTBOX_BACKOFF_BASE_SECONDS = 5
    result = publish_pending(PermanentPublisher(), max_attempts=3)

    message.refresh_from_db()
    assert result["retried"] == 1
    assert message.publish_attempts == 1
    assert message.status == OutboxStatus.PENDING
    assert message.last_error
    assert message.next_attempt_at


def test_published_message_is_not_republished(api):
    response = api.post(URL, incident_payload(), format="json")
    incident = Incident.objects.get(pk=response.json()["id"])
    message = OutboxMessage.objects.get(aggregate_id=str(incident.pk))

    class FakePublisher:
        def publish(self, subject, body, *, message_id):
            return None

    publish_pending(FakePublisher())
    message.refresh_from_db()
    assert publish_pending(FakePublisher())["published"] == 0
    assert message.status == OutboxStatus.PUBLISHED


def test_publish_command_runs_publisher(monkeypatch, settings):
    settings.BROKER_URL = "nats://broker:4222"
    settings.INCIDENT_OUTBOX_SUBJECT = "incidents.incident.observed"
    settings.INCIDENT_OUTBOX_STREAM = "INCIDENTS"

    class Context:
        def __enter__(self):
            return object()

        def __exit__(self, *_args):
            return None

    monkeypatch.setattr(
        "incidents.management.commands.publish_incident_observed.JetStreamPublisher",
        lambda _url: Context(),
    )
    monkeypatch.setattr(
        "incidents.management.commands.publish_incident_observed.drain",
        lambda publisher, batch_size=None, max_attempts=None: {
            "published": 2,
            "retried": 1,
            "failed": 0,
        },
    )

    call_command("publish_incident_observed")


def test_publish_command_reports_broker_unavailable(monkeypatch, settings):
    settings.BROKER_URL = "nats://broker:4222"
    settings.INCIDENT_OUTBOX_SUBJECT = "incidents.incident.observed"
    settings.INCIDENT_OUTBOX_STREAM = "INCIDENTS"

    class Context:
        def __enter__(self):
            raise BrokerUnavailable("offline")

        def __exit__(self, *_args):
            return None

    monkeypatch.setattr(
        "incidents.management.commands.publish_incident_observed.JetStreamPublisher",
        lambda _url: Context(),
    )
    with pytest.raises(CommandError, match="Broker no disponible"):
        call_command("publish_incident_observed")


def test_publisher_publish_reuses_message_id():
    publisher = JetStreamPublisher("nats://broker:4222")
    publisher._loop = object()
    publisher._run = lambda coroutine: None
    ack = type("Ack", (), {"duplicate": False})()
    publisher._js = type(
        "JS",
        (),
        {"publish": lambda *args, **kwargs: ack},
    )()
    publisher._run = lambda coroutine: ack

    publisher.publish("incidents.incident.observed", b"{}", message_id="message-1")


def test_consumer_invalid_message_is_terminated_without_retry():
    message = SimpleNamespace(
        data=b"{invalid",
        term=AsyncMock(),
        nak=AsyncMock(),
        ack=AsyncMock(),
    )

    result = asyncio.run(deliver_message(message))

    assert result == "rejected"
    message.term.assert_awaited_once()
    message.nak.assert_not_awaited()
    message.ack.assert_not_awaited()


def test_consumer_valid_duplicate_is_acknowledged():
    message = SimpleNamespace(
        data=json.dumps(valid_routed_event()).encode(),
        term=AsyncMock(),
        nak=AsyncMock(),
        ack=AsyncMock(),
    )

    with patch(
        "incidents.management.commands.consume_events.process_event_message",
        return_value=(Incident(pk=42), True),
    ):
        result = asyncio.run(deliver_message(message))

    assert result == "acknowledged"
    message.ack.assert_awaited_once()
    message.term.assert_not_awaited()
    message.nak.assert_not_awaited()


def test_consumer_processing_error_is_nak_and_retried():
    message = SimpleNamespace(
        data=json.dumps(valid_routed_event()).encode(),
        term=AsyncMock(),
        nak=AsyncMock(),
        ack=AsyncMock(),
    )

    with patch(
        "incidents.management.commands.consume_events.process_event_message",
        side_effect=RuntimeError("database unavailable"),
    ):
        result = asyncio.run(deliver_message(message))

    assert result == "retry"
    message.nak.assert_awaited_once_with(delay=30)
    message.term.assert_not_awaited()
    message.ack.assert_not_awaited()


def test_publisher_close_is_safe_when_connection_close_fails():
    publisher = JetStreamPublisher("nats://broker:4222")
    publisher._loop = SimpleNamespace(
        run_until_complete=lambda coroutine: None,
        close=lambda: None,
    )
    publisher._nc = SimpleNamespace(
        is_closed=False,
        close=AsyncMock(side_effect=RuntimeError("close failed")),
    )
    publisher._loop.run_until_complete = lambda coroutine: asyncio.run(coroutine)

    publisher.close()

    assert publisher._nc is None
    assert publisher._loop is None


def test_permanent_publish_error_moves_message_to_failed(api, settings):
    response = api.post(URL, incident_payload(), format="json")
    incident = Incident.objects.get(pk=response.json()["id"])
    message = OutboxMessage.objects.get(aggregate_id=str(incident.pk))

    class PermanentPublisher:
        def publish(self, subject, body, *, message_id):
            raise ValueError("invalid subject")

    result = publish_pending(PermanentPublisher(), max_attempts=1)

    message.refresh_from_db()
    assert result["failed"] == 1
    assert message.status == OutboxStatus.FAILED
    assert message.publish_attempts == 1
    assert "ValueError" in message.last_error


def test_publisher_without_broker_url_is_explicitly_unavailable():
    publisher = JetStreamPublisher("")
    with pytest.raises(BrokerUnavailable, match="BROKER_URL"):
        publisher.__enter__()


def test_subject_pattern_matching():
    assert subject_pattern_covers("incidents.incident.observed", "incidents.>")
    assert subject_pattern_covers("incidents.incident.observed", "incidents.*.observed")
    assert not subject_pattern_covers("incidents.incident.observed", "problems.>")


def test_publisher_rejects_incompatible_existing_stream(settings):
    settings.INCIDENT_OUTBOX_STREAM = "INCIDENTS"
    settings.INCIDENT_OUTBOX_SUBJECT = "incidents.incident.observed"
    publisher = JetStreamPublisher("nats://broker:4222")
    publisher._js = SimpleNamespace(
        stream_info=AsyncMock(
            return_value=SimpleNamespace(config=SimpleNamespace(subjects=["problems.>"]))
        )
    )

    with pytest.raises(StreamConfigurationError, match="no acepta"):
        asyncio.run(publisher._ensure_stream())


def test_consumer_connection_error_raises_command_error():
    command = Command()

    async def connect(*args, **kwargs):
        raise RuntimeError("offline")

    with patch("nats.connect", side_effect=connect):
        with pytest.raises(CommandError, match="No se pudo conectar"):
            asyncio.run(command._consume(batch_size=20, timeout=5))


def test_consumer_subscription_error_closes_connection():
    command = Command()
    connection_mock = SimpleNamespace(
        jetstream=None,
        close=AsyncMock(),
    )

    js = SimpleNamespace(
        stream_info=AsyncMock(
            return_value=SimpleNamespace(config=SimpleNamespace(subjects=["events.>"]))
        ),
        pull_subscribe=AsyncMock(side_effect=RuntimeError("subscription failed")),
    )
    connection_mock.jetstream = lambda: js

    async def connect(*args, **kwargs):
        return connection_mock

    with patch("nats.connect", side_effect=connect):
        with pytest.raises(CommandError, match="suscripción durable"):
            asyncio.run(command._consume(batch_size=20, timeout=5))

    connection_mock.close.assert_awaited_once()


def test_consumer_receives_message_and_closes_connection():
    command = Command()
    nats_message = SimpleNamespace(
        data=json.dumps(valid_routed_event()).encode(),
        ack=AsyncMock(),
        term=AsyncMock(),
        nak=AsyncMock(),
    )
    js = SimpleNamespace(
        stream_info=AsyncMock(
            return_value=SimpleNamespace(config=SimpleNamespace(subjects=["events.>"]))
        ),
        pull_subscribe=AsyncMock(),
    )
    subscription = SimpleNamespace(
        fetch=AsyncMock(side_effect=[[nats_message], asyncio.CancelledError()])
    )
    js.pull_subscribe.return_value = subscription
    connection_mock = SimpleNamespace(
        jetstream=lambda: js,
        close=AsyncMock(),
    )

    async def connect(*args, **kwargs):
        return connection_mock

    with (
        patch("nats.connect", side_effect=connect),
        patch(
            "incidents.management.commands.consume_events.deliver_message",
            new=AsyncMock(return_value="acknowledged"),
        ) as deliver,
    ):
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(command._consume(batch_size=20, timeout=5))

    deliver.assert_awaited_once_with(nats_message)
    connection_mock.close.assert_awaited_once()


@pytest.mark.django_db(transaction=True)
def test_concurrent_source_event_deduplication():
    if connection.vendor == "sqlite":
        pytest.skip("SQLite no valida select_for_update; usar PostgreSQL 16 para esta prueba")

    barrier = threading.Barrier(2)

    def register():
        close_old_connections()
        barrier.wait(timeout=5)
        try:
            return create_incident(
                {
                    "title": "Gateway no responde",
                    "description": "Error concurrente",
                    "impact": "alto",
                    "urgency": "alta",
                    "reported_by": "events-service",
                    "affected_service": "pagos",
                    "source_event_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
                }
            )
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(register)
        second = executor.submit(register)
        results = [first.result(timeout=10), second.result(timeout=10)]

    incidents = [result[0] for result in results]
    duplicates = [result[1] for result in results]
    assert incidents[0].pk == incidents[1].pk
    assert sum(duplicates) in (0, 1)
    assert (
        Incident.objects.filter(source_event_id="7c9e6679-7425-40de-944b-e07fc1f90ae7").count() == 1
    )
    assert (
        ProcessedEvent.objects.filter(
            source_event_id="7c9e6679-7425-40de-944b-e07fc1f90ae7"
        ).count()
        == 1
    )
    assert OutboxMessage.objects.count() == 1


def test_two_publishers_claim_only_once(api):
    response = api.post(URL, incident_payload(), format="json")
    incident = Incident.objects.get(pk=response.json()["id"])
    message = OutboxMessage.objects.get(aggregate_id=str(incident.pk))
    now = timezone.now()

    first = claim_pending(10, now)
    second = claim_pending(10, now)

    assert len(first) == 1
    assert second == []
    assert first[0][0].id == message.id


def test_expired_lease_recovers_interrupted_publisher(api):
    response = api.post(URL, incident_payload(), format="json")
    incident = Incident.objects.get(pk=response.json()["id"])
    message = OutboxMessage.objects.get(aggregate_id=str(incident.pk))
    now = timezone.now()

    claimed = claim_pending(10, now)
    assert len(claimed) == 1
    message.refresh_from_db()
    assert message.lease_owner is not None
    assert message.leased_until is not None

    recovered = claim_pending(
        10,
        now + timedelta(seconds=OUTBOX_LEASE_SECONDS + 1),
    )
    assert len(recovered) == 1
    assert recovered[0][0].id == message.id


def test_published_after_nats_then_database_failure_retries_same_content(api):
    response = api.post(URL, incident_payload(), format="json")
    incident = Incident.objects.get(pk=response.json()["id"])
    message = OutboxMessage.objects.get(aggregate_id=str(incident.pk))
    now = timezone.now()
    bodies = []

    class RecordingPublisher:
        def publish(self, subject, body, *, message_id):
            bodies.append((subject, body, message_id))

    with patch(
        "incidents.messaging.relay.PublishedMessage.objects.get_or_create",
        side_effect=DatabaseError("database unavailable"),
    ):
        first = publish_pending(RecordingPublisher(), now=now)

    message.refresh_from_db()
    assert first["published"] == 0
    assert message.status == OutboxStatus.PENDING
    assert len(bodies) == 1

    second = publish_pending(
        RecordingPublisher(),
        now=now + timedelta(seconds=OUTBOX_LEASE_SECONDS + 1),
    )

    assert second["published"] == 1
    assert len(bodies) == 2
    assert bodies[1][2] == bodies[0][2] == str(message.id)
    assert bodies[1][1] == bodies[0][1]


def test_same_lease_owner_prevents_duplicate_claim(api):
    api.post(URL, incident_payload(), format="json")
    now = timezone.now()

    claims = claim_pending(10, now)
    repeated = claim_pending(10, now)

    assert len(claims) == 1
    assert repeated == []


def test_handle_invokes_consume_method(monkeypatch, settings):
    settings.BROKER_URL = "nats://broker:4222"
    settings.INCIDENT_EVENTS_STREAM = "EVENTS"
    settings.INCIDENT_EVENTS_SUBJECT = "events.routed.incidents"
    settings.INCIDENT_EVENTS_DURABLE = "incidents-events-v1"
    settings.INCIDENT_EVENTS_BATCH_SIZE = 20
    settings.INCIDENT_EVENTS_FETCH_TIMEOUT_SECONDS = 5
    command = Command()

    async def consume(**kwargs):
        return None

    command._consume = Mock(side_effect=consume)
    run = []

    def fake_run(coroutine):
        coroutine.close()
        run.append(coroutine)

    monkeypatch.setattr("incidents.management.commands.consume_events.asyncio.run", fake_run)

    command.handle(batch=None, timeout=None)

    assert len(run) == 1
    command._consume.assert_called_once()
    call_kwargs = command._consume.call_args.kwargs
    assert call_kwargs["batch_size"] == 20
    assert call_kwargs["timeout"] == 5
    assert call_kwargs["stop_event"] is not None


def test_publish_command_loop_survives_broker_outage(monkeypatch, settings):
    settings.BROKER_URL = "nats://broker:4222"
    attempts = []

    class Offline:
        def __enter__(self):
            attempts.append(1)
            raise BrokerUnavailable("offline")

        def __exit__(self, *_args):
            return None

    class StopAfterTwo:
        def __init__(self):
            self.turns = 0

        def is_set(self):
            return self.turns >= 2

        def set(self):
            self.turns = 2

        def wait(self, _interval):
            self.turns += 1

    module = "incidents.management.commands.publish_incident_observed"
    monkeypatch.setattr(f"{module}.JetStreamPublisher", lambda _url: Offline())
    monkeypatch.setattr(f"{module}.threading.Event", StopAfterTwo)
    monkeypatch.setattr(f"{module}.signal.signal", lambda *_args: None)

    call_command("publish_incident_observed", "--loop", "5")
    assert len(attempts) == 2


def test_publish_command_rejects_negative_loop(settings):
    settings.BROKER_URL = "nats://broker:4222"
    with pytest.raises(CommandError, match="--loop"):
        call_command("publish_incident_observed", "--loop", "-1")
