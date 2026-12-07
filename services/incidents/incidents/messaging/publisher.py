import asyncio
import logging

from django.conf import settings

logger = logging.getLogger(__name__)


class BrokerUnavailable(Exception):
    pass


class StreamConfigurationError(Exception):
    pass


def subject_pattern_covers(subject, pattern):
    subject_parts = subject.split(".")
    pattern_parts = pattern.split(".")
    for index, pattern_part in enumerate(pattern_parts):
        if pattern_part == ">":
            return True
        if index >= len(subject_parts):
            return False
        if pattern_part != "*" and pattern_part != subject_parts[index]:
            return False
    return len(subject_parts) == len(pattern_parts)


class JetStreamPublisher:
    def __init__(self, url=None):
        self.url = url or settings.BROKER_URL
        self.timeout = settings.INCIDENT_OUTBOX_PUBLISH_TIMEOUT_SECONDS
        self._loop = None
        self._nc = None
        self._js = None

    def _run(self, coroutine):
        return self._loop.run_until_complete(coroutine)

    async def _connect(self):
        import nats

        return await asyncio.wait_for(
            nats.connect(
                servers=[self.url],
                connect_timeout=self.timeout,
                allow_reconnect=False,
                max_reconnect_attempts=1,
            ),
            timeout=self.timeout * 3,
        )

    def __enter__(self):
        if not self.url:
            raise BrokerUnavailable("BROKER_URL no está configurado.")
        self._loop = asyncio.new_event_loop()
        try:
            self._nc = self._run(self._connect())
            self._js = self._nc.jetstream(timeout=self.timeout)
            self._run(self._ensure_stream())
        except StreamConfigurationError:
            self.close()
            raise
        except Exception:
            self.close()
            raise BrokerUnavailable("No se pudo usar JetStream.") from None
        return self

    def __exit__(self, *_exc):
        self.close()

    def close(self):
        if self._nc is not None and not self._nc.is_closed:
            try:
                self._run(self._nc.close())
            except Exception:
                logger.debug("incident_outbox_broker_close_failed")
        if self._loop is not None:
            self._loop.close()
        self._nc = self._js = self._loop = None

    async def _ensure_stream(self):
        from nats.js.errors import NotFoundError

        try:
            stream = await self._js.stream_info(settings.INCIDENT_OUTBOX_STREAM)
        except NotFoundError:
            await self._js.add_stream(
                name=settings.INCIDENT_OUTBOX_STREAM,
                subjects=[settings.INCIDENT_OUTBOX_SUBJECT],
                max_age=settings.INCIDENT_OUTBOX_STREAM_MAX_AGE_DAYS * 24 * 3600,
            )
            return

        subjects = stream.config.subjects or []
        if not any(
            subject_pattern_covers(settings.INCIDENT_OUTBOX_SUBJECT, pattern)
            for pattern in subjects
        ):
            raise StreamConfigurationError("El stream existente no acepta el subject configurado.")

    def publish(self, subject, body, *, message_id):
        from nats.errors import BadHeaderError, BadSubjectError, MaxPayloadError
        from nats.errors import Error as NatsError
        from nats.errors import TimeoutError as NatsTimeoutError

        from .relay import TransientPublishError

        try:
            ack = self._run(
                self._js.publish(
                    subject,
                    body,
                    headers={"Nats-Msg-Id": message_id},
                    timeout=self.timeout,
                )
            )
        except (BadSubjectError, BadHeaderError, MaxPayloadError) as error:
            raise ValueError(str(error)) from None
        except (TimeoutError, NatsTimeoutError, NatsError, OSError) as error:
            raise TransientPublishError(str(error)) from None
        if ack.duplicate:
            logger.info("incident_outbox_duplicate_discarded", extra={"message_id": message_id})
