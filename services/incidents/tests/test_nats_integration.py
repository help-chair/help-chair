import os
import uuid

import pytest

from incidents.messaging.publisher import JetStreamPublisher

NATS_TEST_URL = os.environ.get("NATS_TEST_URL", "")


pytestmark = pytest.mark.skipif(
    not NATS_TEST_URL,
    reason="NATS_TEST_URL no está definido",
)


def test_real_jetstream_publish_is_confirmed(settings):
    settings.INCIDENT_OUTBOX_STREAM = "INCIDENTS_TEST"
    settings.INCIDENT_OUTBOX_SUBJECT = "incidents.test.integration"
    settings.INCIDENT_OUTBOX_STREAM_MAX_AGE_DAYS = 1
    settings.INCIDENT_OUTBOX_PUBLISH_TIMEOUT_SECONDS = 5
    message_id = str(uuid.uuid4())

    with JetStreamPublisher(NATS_TEST_URL) as publisher:
        publisher.publish(
            "incidents.test.integration",
            b'{"test":true}',
            message_id=message_id,
        )
