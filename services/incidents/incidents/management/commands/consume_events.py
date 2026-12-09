import asyncio
import json
import logging
import signal

from asgiref.sync import sync_to_async
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from nats.js.errors import NotFoundError

from incidents.messaging.incoming import InvalidEventMessage, process_event_message
from incidents.messaging.service import ReceivedEventConflict

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Consume event.routed dirigidos a Incidents desde NATS JetStream."

    def add_arguments(self, parser):
        parser.add_argument("--batch", type=int, default=None)
        parser.add_argument("--timeout", type=float, default=None)

    def handle(self, *args, **options):
        if not settings.BROKER_URL:
            raise CommandError("Define BROKER_URL para consumir eventos de Events.")
        if not settings.INCIDENT_EVENTS_STREAM:
            raise CommandError("Define INCIDENT_EVENTS_STREAM.")
        if not settings.INCIDENT_EVENTS_SUBJECT:
            raise CommandError("Define INCIDENT_EVENTS_SUBJECT.")
        if not settings.INCIDENT_EVENTS_DURABLE:
            raise CommandError("Define INCIDENT_EVENTS_DURABLE.")
        batch_size = options["batch"] or settings.INCIDENT_EVENTS_BATCH_SIZE
        timeout = options["timeout"] or settings.INCIDENT_EVENTS_FETCH_TIMEOUT_SECONDS
        if batch_size < 1 or timeout <= 0:
            raise CommandError("batch debe ser positivo y timeout debe ser mayor que cero.")
        stop_event = asyncio.Event()

        def request_stop(_signum, _frame):
            stop_event.set()

        for name in ("SIGTERM", "SIGINT"):
            if hasattr(signal, name):
                signal.signal(getattr(signal, name), request_stop)

        asyncio.run(
            self._consume(
                batch_size=batch_size,
                timeout=timeout,
                stop_event=stop_event,
            )
        )

    async def _consume(self, *, batch_size, timeout, stop_event=None):
        import nats
        from nats.errors import TimeoutError as NatsTimeoutError

        try:
            connection = await nats.connect(
                servers=[settings.BROKER_URL],
                allow_reconnect=True,
                max_reconnect_attempts=-1,
            )
        except Exception:
            raise CommandError("No se pudo conectar al broker de Events.") from None

        try:
            js = connection.jetstream()
            try:
                stream_info = await js.stream_info(settings.INCIDENT_EVENTS_STREAM)
            except NotFoundError:
                raise CommandError(
                    f"Stream {settings.INCIDENT_EVENTS_STREAM} no existe; Events debe crearlo."
                ) from None

            from incidents.messaging.publisher import subject_pattern_covers

            subjects = getattr(stream_info.config, "subjects", []) or []
            if not any(
                subject_pattern_covers(settings.INCIDENT_EVENTS_SUBJECT, pattern)
                for pattern in subjects
            ):
                raise CommandError("El stream de Events no acepta INCIDENT_EVENTS_SUBJECT.")

            try:
                subscription = await js.pull_subscribe(
                    settings.INCIDENT_EVENTS_SUBJECT,
                    durable=settings.INCIDENT_EVENTS_DURABLE,
                    stream=settings.INCIDENT_EVENTS_STREAM,
                )
            except Exception:
                raise CommandError("No se pudo crear la suscripción durable de Events.") from None

            logger.info(
                "incident_event_consumer_started",
                extra={
                    "stream": settings.INCIDENT_EVENTS_STREAM,
                    "subject": settings.INCIDENT_EVENTS_SUBJECT,
                    "durable": settings.INCIDENT_EVENTS_DURABLE,
                },
            )

            while stop_event is None or not stop_event.is_set():
                try:
                    messages = await subscription.fetch(
                        batch=batch_size,
                        timeout=timeout,
                    )
                except NatsTimeoutError:
                    continue

                for message in messages:
                    await deliver_message(message)
        finally:
            await connection.close()


async def deliver_message(message):

    try:
        envelope = json.loads(message.data)
        _, duplicate = await sync_to_async(
            process_event_message,
            thread_sensitive=True,
        )(envelope)
    except (
        UnicodeDecodeError,
        json.JSONDecodeError,
        InvalidEventMessage,
        ReceivedEventConflict,
    ):
        logger.warning("incident_event_message_rejected")
        await message.term()
        return "rejected"
    except Exception:
        logger.exception("incident_event_message_failed")
        await message.nak(delay=30)
        return "retry"

    await message.ack()
    logger.debug(
        "incident_event_message_acknowledged",
        extra={"duplicate": duplicate},
    )
    return "acknowledged"
