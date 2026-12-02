"""Consume mensajes durables de Accesos desde NATS JetStream."""

import asyncio
import json
import logging

from asgiref.sync import sync_to_async
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from nats.js.api import StreamConfig
from nats.js.errors import NotFoundError

from events.broker_tls import BrokerTLSConfigurationError, broker_tls_options
from events.services.access_ingestion import InvalidAccessMessage, process_access_message

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Consume eventos de seguridad de Accesos desde NATS JetStream."

    def add_arguments(self, parser):
        parser.add_argument("--batch", type=int, default=None)
        parser.add_argument("--timeout", type=float, default=None)

    def handle(self, *args, **options):
        if not settings.BROKER_URL:
            raise CommandError("Define BROKER_URL para consumir mensajes de Accesos.")
        batch_size = options["batch"] or settings.ACCESS_EVENTS_BATCH_SIZE
        timeout = options["timeout"] or settings.ACCESS_EVENTS_FETCH_TIMEOUT_SECONDS
        if batch_size < 1 or timeout <= 0:
            raise CommandError("batch debe ser positivo y timeout debe ser mayor que cero.")
        asyncio.run(self._consume(batch_size=batch_size, timeout=timeout))

    async def _consume(self, *, batch_size, timeout):
        import nats
        from nats.errors import TimeoutError as NatsTimeoutError

        try:
            tls_options = broker_tls_options(settings.BROKER_URL)
        except BrokerTLSConfigurationError as error:
            raise CommandError(str(error)) from None

        async def on_error(_error):
            logger.warning("access_consumer_broker_client_error")

        try:
            connection = await nats.connect(
                servers=[settings.BROKER_URL], error_cb=on_error, **tls_options
            )
        except Exception:
            raise CommandError("No se pudo conectar al broker de Accesos.") from None
        try:
            js = connection.jetstream()
            try:
                await js.stream_info(settings.ACCESS_EVENTS_STREAM)
            except NotFoundError:
                await js.add_stream(
                    StreamConfig(
                        name=settings.ACCESS_EVENTS_STREAM,
                        subjects=[settings.ACCESS_EVENTS_SUBJECT],
                        max_age=7 * 24 * 3600,
                    )
                )

            subscription = await js.pull_subscribe(
                settings.ACCESS_EVENTS_SUBJECT,
                durable=settings.ACCESS_EVENTS_DURABLE,
                stream=settings.ACCESS_EVENTS_STREAM,
            )
            logger.info(
                "access_consumer_started",
                extra={
                    "stream": settings.ACCESS_EVENTS_STREAM,
                    "subject": settings.ACCESS_EVENTS_SUBJECT,
                    "durable": settings.ACCESS_EVENTS_DURABLE,
                },
            )
            while True:
                try:
                    messages = await subscription.fetch(batch=batch_size, timeout=timeout)
                except NatsTimeoutError:
                    continue
                for message in messages:
                    try:
                        envelope = json.loads(message.data)
                        result = await sync_to_async(process_access_message, thread_sensitive=True)(
                            envelope
                        )
                    except (
                        UnicodeDecodeError,
                        json.JSONDecodeError,
                        InvalidAccessMessage,
                    ) as error:
                        logger.error(
                            "access_message_rejected",
                            extra={"error": str(error)},
                        )
                        await message.term()
                        continue
                    except Exception:
                        logger.exception("access_message_failed")
                        await message.nak(delay=30)
                        continue
                    await message.ack()
                    logger.debug(
                        "access_message_acknowledged",
                        extra={
                            "duplicate": result.duplicate,
                            "event_id": str(result.event.id) if result.event else None,
                        },
                    )
        finally:
            await connection.close()
