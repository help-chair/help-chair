"""Aprovisionamiento idempotente y rechazo de cambios destructivos."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from nats.js.api import AckPolicy, ConsumerConfig, RetentionPolicy, StorageType, StreamConfig
from nats.js.errors import NotFoundError

from recurrence.provisioning import provision
from recurrence.validation import ObservationError


@pytest.fixture
def resources(monkeypatch):
    for name, value in {
        "OBSERVATIONS_MAX_BYTES": "131072",
        "OBSERVATIONS_MAX_AGE_SECONDS": "3600",
        "OBSERVATIONS_ACK_WAIT_SECONDS": "30",
        "OBSERVATIONS_MAX_DELIVER": "3",
    }.items():
        monkeypatch.setenv(name, value)
    context = SimpleNamespace(stream="OBS", consumer="PROBLEMS", subject="incidents.observed")
    stream = StreamConfig(
        subjects=[context.subject],
        storage=StorageType.FILE,
        retention=RetentionPolicy.LIMITS,
        max_msg_size=65536,
        max_bytes=131072,
        max_age=3600,
    )
    consumer = ConsumerConfig(
        durable_name=context.consumer,
        filter_subject=context.subject,
        ack_policy=AckPolicy.EXPLICIT,
        ack_wait=30,
        max_deliver=3,
        max_ack_pending=1,
    )
    subscription = SimpleNamespace(unsubscribe=AsyncMock())
    js = SimpleNamespace(
        stream_info=AsyncMock(return_value=SimpleNamespace(config=stream)),
        consumer_info=AsyncMock(return_value=SimpleNamespace(config=consumer)),
        add_stream=AsyncMock(),
        add_consumer=AsyncMock(),
        pull_subscribe_bind=AsyncMock(return_value=subscription),
    )
    return context, js, stream, consumer


def test_existing_resources_are_only_verified(resources):
    context, js, _, _ = resources
    asyncio.run(provision(js, context))
    js.add_stream.assert_not_called()
    js.add_consumer.assert_not_called()


def test_missing_resources_are_created(resources):
    context, js, stream, consumer = resources
    js.stream_info.side_effect = [
        NotFoundError(),
        SimpleNamespace(config=stream),
        SimpleNamespace(config=stream),
    ]
    js.consumer_info.side_effect = [NotFoundError(), SimpleNamespace(config=consumer)]
    js.add_consumer.return_value = SimpleNamespace(config=consumer)
    asyncio.run(provision(js, context))
    js.add_stream.assert_awaited_once()
    js.add_consumer.assert_awaited_once()


@pytest.mark.parametrize("field,value", [("subjects", ["other"]), ("max_bytes", 1)])
def test_incompatible_stream_is_not_modified(resources, field, value):
    context, js, stream, _ = resources
    setattr(stream, field, value)
    with pytest.raises(ObservationError):
        asyncio.run(provision(js, context))
    js.add_consumer.assert_not_called()
    js.add_stream.assert_not_called()


def test_incompatible_consumer_is_not_modified(resources):
    context, js, _, consumer = resources
    consumer.max_ack_pending = 2
    with pytest.raises(ObservationError):
        asyncio.run(provision(js, context))
    js.add_consumer.assert_not_called()
