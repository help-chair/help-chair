"""Consumidor de recursos JetStream provisionados; confianza en mTLS y ACL del broker."""

import asyncio
import json
import re
import signal
import ssl
import stat
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import nats
from django.db import close_old_connections, transaction
from django.utils import timezone
from nats.errors import TimeoutError as NatsTimeout
from nats.js.api import AckPolicy, RetentionPolicy, StorageType

from recurrence.cli import _constant, _object, required
from recurrence.observations import ingest
from recurrence.validation import ObservationError, reference

MAX_MESSAGE = 65536


@dataclass(frozen=True, repr=False)
class BrokerContext:
    url: str
    company: str
    subject: str
    stream: str
    consumer: str
    tls: ssl.SSLContext


def configuration():
    """Sin defaults ni flags de confianza: solo entorno y material TLS administrados."""
    url = required("OBSERVATIONS_NATS_URL")
    parts = urlsplit(url)
    if (
        parts.scheme != "tls"
        or not parts.hostname
        or not parts.port
        or parts.username is not None
        or parts.password is not None
        or parts.path
        or parts.query
        or parts.fragment
        or any(c.isspace() for c in url)
    ):
        raise ObservationError("invalid-broker-destination")
    names = [
        required(name)
        for name in (
            "OBSERVATIONS_NATS_SUBJECT",
            "OBSERVATIONS_NATS_STREAM",
            "OBSERVATIONS_NATS_CONSUMER",
        )
    ]
    if not re.fullmatch(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*", names[0]):
        raise ObservationError("exact-subject-required")
    if not all(re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value) for value in names[1:]):
        raise ObservationError("invalid-broker-resource")
    company = reference(required("EMPRESA_ID"))
    ca, certificate, key = [
        Path(required(name))
        for name in ("OBSERVATIONS_TLS_CA", "OBSERVATIONS_TLS_CERT", "OBSERVATIONS_TLS_KEY")
    ]
    if not all(path.is_absolute() and path.is_file() for path in (ca, certificate, key)):
        raise ObservationError("tls-files-required")
    if not stat.S_ISREG(key.stat().st_mode) or key.stat().st_mode & 0o037:
        raise ObservationError("private-key-permissions")
    tls = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=str(ca))
    tls.minimum_version = ssl.TLSVersion.TLSv1_2

    def no_interactive_password():
        raise ObservationError("encrypted-key-not-supported")

    tls.load_cert_chain(str(certificate), str(key), password=no_interactive_password)
    return BrokerContext(url, company, *names, tls)


def persist(data, context):
    """Retorna solo después del commit externo, en hilo sin transacción heredada."""
    close_old_connections()
    try:
        if len(data) > MAX_MESSAGE:
            raise ObservationError("message-too-large")
        message = json.loads(
            data.decode("utf-8"), object_pairs_hook=_object, parse_constant=_constant
        )
        with transaction.atomic(durable=True):
            return ingest(
                message,
                company_ref=context.company,
                producer="incidents",
                received_at=timezone.now(),
            )
    finally:
        close_old_connections()


async def deliver(message, context):
    """Subject/metadata son comprobaciones del canal; headers/payload no autorizan."""
    metadata = message.metadata
    if (
        message.subject != context.subject
        or metadata.stream != context.stream
        or metadata.consumer != context.consumer
    ):
        raise ObservationError("unexpected-delivery-channel")
    await asyncio.to_thread(persist, message.data, context)
    # Si se pierde este ACK, la reentrega reutiliza la deduplicación PostgreSQL.
    await message.ack_sync(timeout=3)


async def bind(js, context):
    stream = (await js.stream_info(context.stream)).config
    consumer = (await js.consumer_info(context.stream, context.consumer)).config
    if (
        stream.subjects != [context.subject]
        or stream.storage != StorageType.FILE
        or stream.retention != RetentionPolicy.LIMITS
        or stream.mirror
        or stream.sources
        or not stream.max_msg_size
        or not 0 < stream.max_msg_size <= MAX_MESSAGE
        or consumer.durable_name != context.consumer
        or consumer.deliver_subject
        or consumer.filter_subject != context.subject
        or consumer.filter_subjects
        or consumer.ack_policy != AckPolicy.EXPLICIT
        or consumer.headers_only
        or not consumer.ack_wait
        or consumer.ack_wait <= 0
        or not consumer.max_deliver
        or consumer.max_deliver <= 0
        or consumer.max_ack_pending != 1
    ):
        raise ObservationError("broker-resources-not-compatible")
    return await js.pull_subscribe_bind(
        consumer=context.consumer,
        stream=context.stream,
        pending_msgs_limit=1,
        pending_bytes_limit=MAX_MESSAGE,
    )


async def consume(context, stop=None):
    stop = stop if stop is not None else asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    failed = asyncio.Event()

    async def error_callback(error):
        # Evita callback por defecto de nats-py que registra excepciones privadas.
        failed.set()

    client = nats.NATS()
    try:
        await client.connect(
            servers=[context.url],
            tls=context.tls,
            tls_handshake_first=True,
            allow_reconnect=False,
            connect_timeout=3,
            error_cb=error_callback,
        )
        subscription = await bind(client.jetstream(), context)
        while not stop.is_set():
            if failed.is_set() or client.is_closed:
                raise ObservationError("broker-connection-failed")
            try:
                messages = await subscription.fetch(batch=1, timeout=1)
            except NatsTimeout:
                continue
            for message in messages:
                await deliver(message, context)
    finally:
        await client.close()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.remove_signal_handler(sig)
