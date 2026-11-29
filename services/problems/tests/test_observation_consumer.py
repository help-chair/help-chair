"""Casos críticos del transporte: recursos cerrados, commit/ACK y mensajes privados."""

import asyncio
import io
import json
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from nats.errors import TimeoutError as NatsTimeout
from nats.js.api import AckPolicy, ConsumerConfig, RetentionPolicy, StorageType, StreamConfig

from recurrence.consumer import BrokerContext, bind, configuration, consume, deliver
from recurrence.models import IncidentObservation, ProcessedObservation

CANONICAL = (
    Path(__file__).resolve().parents[3]
    / "contracts/messages/incidents-problems/examples/observed.json"
)


@pytest.fixture
def context():
    return BrokerContext(
        "tls://broker.invalid:4222",
        "empresa-sintetica-36",
        "incidents.observed",
        "OBSERVED",
        "PROBLEMS",
        Mock(),
    )


@pytest.fixture
def delivery(context):
    return SimpleNamespace(
        subject=context.subject,
        metadata=SimpleNamespace(stream=context.stream, consumer=context.consumer),
        data=CANONICAL.read_bytes(),
        headers={"company": "no-confiable"},
        ack_sync=AsyncMock(),
    )


def broker_resources(context):
    stream = StreamConfig(
        subjects=[context.subject],
        storage=StorageType.FILE,
        retention=RetentionPolicy.LIMITS,
        max_msg_size=65536,
    )
    consumer = ConsumerConfig(
        durable_name=context.consumer,
        filter_subject=context.subject,
        ack_policy=AckPolicy.EXPLICIT,
        ack_wait=30,
        max_deliver=3,
        max_ack_pending=1,
    )
    return SimpleNamespace(
        stream_info=AsyncMock(return_value=SimpleNamespace(config=stream)),
        consumer_info=AsyncMock(return_value=SimpleNamespace(config=consumer)),
        pull_subscribe_bind=AsyncMock(),
    )


def test_disabled_without_configuration(monkeypatch):
    monkeypatch.delenv("OBSERVATIONS_NATS_URL", raising=False)
    with patch("recurrence.consumer.nats.NATS") as network:
        with pytest.raises(CommandError, match="details suppressed"):
            call_command("consume_observations", stdout=io.StringIO())
        network.assert_not_called()


@pytest.mark.parametrize(
    "url",
    [
        "nats://broker:4222",
        "tls://private:secret@broker:4222",
        "tls://broker:4222?secret",
        "tls://broker:4222/other",
    ],
)
def test_refuses_untrusted_destinations(monkeypatch, url):
    monkeypatch.setenv("OBSERVATIONS_NATS_URL", url)
    with pytest.raises(ValueError):
        configuration()


def test_explicit_tls_and_private_key(tmp_path, monkeypatch):
    values = {
        "OBSERVATIONS_NATS_URL": "tls://broker.invalid:4222",
        "EMPRESA_ID": "stack-sintetico",
        "OBSERVATIONS_NATS_SUBJECT": "incidents.observed",
        "OBSERVATIONS_NATS_STREAM": "OBS",
        "OBSERVATIONS_NATS_CONSUMER": "PRB",
    }
    for name in ("OBSERVATIONS_TLS_CA", "OBSERVATIONS_TLS_CERT", "OBSERVATIONS_TLS_KEY"):
        path = tmp_path / name
        path.write_text("certificado-sintetico-no-utilizable")
        path.chmod(0o600)
        values[name] = str(path)
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    with patch("recurrence.consumer.ssl.create_default_context") as factory:
        result = configuration()
        assert result.company == "stack-sintetico"
        factory.return_value.load_cert_chain.assert_called_once()
        Path(values["OBSERVATIONS_TLS_KEY"]).chmod(0o644)
        with pytest.raises(ValueError, match="private-key-permissions"):
            configuration()
    monkeypatch.setenv("OBSERVATIONS_NATS_SUBJECT", "incidents.>")
    with pytest.raises(ValueError, match="exact-subject-required"):
        configuration()


def test_binds_without_creating_resources(context):
    js = broker_resources(context)
    asyncio.run(bind(js, context))
    js.pull_subscribe_bind.assert_awaited_once_with(
        consumer=context.consumer,
        stream=context.stream,
        pending_msgs_limit=1,
        pending_bytes_limit=65536,
    )


@pytest.mark.parametrize(
    "resource,field,value",
    [
        ("stream", "subjects", ["incidents.>"]),
        ("stream", "storage", StorageType.MEMORY),
        ("stream", "retention", RetentionPolicy.WORK_QUEUE),
        ("stream", "max_msg_size", -1),
        ("consumer", "filter_subject", "other"),
        ("consumer", "ack_policy", AckPolicy.NONE),
        ("consumer", "deliver_subject", "push"),
        ("consumer", "max_deliver", -1),
    ],
)
def test_rejects_unsafe_broker_resources(context, resource, field, value):
    js = broker_resources(context)
    setattr(getattr(js, resource + "_info").return_value.config, field, value)
    with pytest.raises(ValueError, match="not-compatible"):
        asyncio.run(bind(js, context))
    js.pull_subscribe_bind.assert_not_awaited()


@pytest.mark.django_db(transaction=True)
def test_commit_precedes_ack_and_redelivery_is_durable(context, delivery):
    async def check_commit(**kwargs):
        def check():
            assert IncidentObservation.objects.count() == ProcessedObservation.objects.count() == 1

        await asyncio.to_thread(check)

    delivery.ack_sync.side_effect = check_commit
    asyncio.run(deliver(delivery, context))
    delivery.ack_sync.side_effect = TimeoutError("private-ack-error")
    with pytest.raises(TimeoutError):
        asyncio.run(deliver(delivery, context))
    delivery.ack_sync.side_effect = check_commit
    asyncio.run(deliver(delivery, context))
    assert IncidentObservation.objects.count() == ProcessedObservation.objects.count() == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("change", ["company", "producer", "invalid", "conflict", "rollback"])
def test_rejection_never_acknowledges_or_overwrites(context, delivery, change):
    message = json.loads(delivery.data)
    if change == "conflict":
        asyncio.run(deliver(delivery, context))
        delivery.ack_sync.reset_mock()
        message["payload"]["affected_service"] = "otro-servicio"
    elif change == "company":
        message["payload"]["company_ref"] = "empresa-ajena"
    elif change == "producer":
        message["origin"] = "events"
    delivery.data = b'{"id":1,"id":2}' if change == "invalid" else json.dumps(message).encode()
    with (
        patch.object(ProcessedObservation.objects, "create", side_effect=RuntimeError)
        if change == "rollback"
        else nullcontext()
    ):
        with pytest.raises((ValueError, RuntimeError)):
            asyncio.run(deliver(delivery, context))
    delivery.ack_sync.assert_not_awaited()
    assert (
        IncidentObservation.objects.count()
        == ProcessedObservation.objects.count()
        == int(change == "conflict")
    )


def test_foreign_delivery_metadata_is_rejected_before_database(context, delivery):
    delivery.metadata.stream = "FOREIGN"
    with patch("recurrence.consumer.persist") as database:
        with pytest.raises(ValueError, match="unexpected-delivery-channel"):
            asyncio.run(deliver(delivery, context))
        database.assert_not_called()
    delivery.ack_sync.assert_not_awaited()


def test_connects_only_with_mutual_tls_and_sanitized_callback(context):
    stop = asyncio.Event()
    stop.set()
    client = SimpleNamespace(connect=AsyncMock(), close=AsyncMock(), jetstream=Mock())
    with (
        patch("recurrence.consumer.nats.NATS", return_value=client),
        patch("recurrence.consumer.bind", new=AsyncMock()),
    ):
        asyncio.run(consume(context, stop))
    options = client.connect.call_args.kwargs
    assert options["tls"] is context.tls and options["tls_handshake_first"] is True
    assert options["allow_reconnect"] is False
    assert options["servers"] == [context.url]
    client.close.assert_awaited_once()


@pytest.mark.parametrize("failure", [False, True])
def test_fetch_timeout_then_processing_closes_without_discard(context, delivery, failure):
    async def scenario():
        stop = asyncio.Event()

        async def fetched(**kwargs):
            stop.set()
            return [delivery]

        subscription = SimpleNamespace(fetch=AsyncMock())
        attempts = 0

        async def fetch(**kwargs):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise NatsTimeout
            return await fetched(**kwargs)

        subscription.fetch.side_effect = fetch
        client = SimpleNamespace(
            connect=AsyncMock(), close=AsyncMock(), jetstream=Mock(), is_closed=False
        )
        processing = AsyncMock(side_effect=RuntimeError if failure else None)
        with (
            patch("recurrence.consumer.nats.NATS", return_value=client),
            patch("recurrence.consumer.bind", new=AsyncMock(return_value=subscription)),
            patch("recurrence.consumer.deliver", new=processing),
        ):
            if failure:
                with pytest.raises(RuntimeError):
                    await consume(context, stop)
            else:
                await consume(context, stop)
        processing.assert_awaited_once_with(delivery, context)
        assert attempts == 2
        client.close.assert_awaited_once()

    asyncio.run(scenario())
