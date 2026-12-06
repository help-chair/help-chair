"""Publicador de NATS JetStream.

A diferencia de Eventos, este publicador **no crea el stream**: Problemas aprovisiona el suyo
con el subject exacto del contrato (`incidents.incident.observed`) y es quien lo controla. Aquí
solo se publica en ese subject, con la cabecera `Nats-Msg-Id` (idempotencia) y, si se configura
OUTBOX_STREAM, `Nats-Expected-Stream` para no escribir en un stream ajeno.
`nats` se importa dentro de las funciones para que el resto del servicio no lo necesite.
"""

import asyncio
import logging

from django.conf import settings

from .relay import TransientPublishError
from .tls import broker_tls_options

logger = logging.getLogger(__name__)


class BrokerUnavailable(TransientPublishError):
    """No hay conexión con el broker o no tiene JetStream activo."""


class JetStreamPublisher:
    """Usable como contexto: `with JetStreamPublisher(url) as p: p.publish(...)`."""

    def __init__(self, url: str, *, stream=None, timeout=None):
        self.url = url
        self.stream = stream if stream is not None else settings.OUTBOX_STREAM
        self.timeout = timeout or settings.OUTBOX_PUBLISH_TIMEOUT_SECONDS
        self._loop = None
        self._nc = None
        self._js = None

    def _run(self, coroutine):
        return self._loop.run_until_complete(coroutine)

    async def _connect(self):
        import nats

        tls_options = broker_tls_options(self.url)

        async def on_error(_error):  # no imprimir URL ni credenciales
            logger.debug("outbox_broker_client_error")

        return await asyncio.wait_for(
            nats.connect(
                servers=[self.url],
                connect_timeout=self.timeout,
                allow_reconnect=False,
                max_reconnect_attempts=1,
                reconnect_time_wait=0.5,
                error_cb=on_error,
                **tls_options,
            ),
            timeout=self.timeout * 3,
        )

    def __enter__(self) -> "JetStreamPublisher":
        self._loop = asyncio.new_event_loop()
        try:
            self._nc = self._run(self._connect())
            self._js = self._nc.jetstream(timeout=self.timeout)
        except Exception:
            self.close()
            raise BrokerUnavailable("No se pudo usar JetStream en el broker.") from None
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def close(self) -> None:
        if self._nc is not None and not self._nc.is_closed:
            try:
                self._run(self._nc.close())
            except Exception:  # noqa: BLE001 - cerrar no debe tapar el error original
                logger.debug("outbox_broker_close_failed")
        if self._loop is not None:
            self._loop.close()
        self._nc = self._js = self._loop = None

    def publish(self, subject: str, body: bytes, *, message_id: str) -> None:
        from nats.errors import BadHeaderError, BadSubjectError, MaxPayloadError
        from nats.errors import Error as NatsError
        from nats.js.errors import APIError, ServerError, ServiceUnavailableError

        headers = {"Nats-Msg-Id": message_id}
        if self.stream:
            headers["Nats-Expected-Stream"] = self.stream
        try:
            ack = self._run(self._js.publish(subject, body, headers=headers, timeout=self.timeout))
        except (MaxPayloadError, BadSubjectError, BadHeaderError):
            raise  # del mensaje: cuenta para FAILED
        except (ServiceUnavailableError, ServerError) as error:
            raise TransientPublishError(repr(error)) from error
        except APIError:
            raise  # JetStream rechazó el mensaje (p. ej. stream distinto al esperado)
        except (TimeoutError, NatsError, OSError) as error:
            raise TransientPublishError(repr(error)) from error
        if ack.duplicate:
            logger.info(
                "outbox_duplicate_discarded",
                extra={"message_id": message_id, "stream": ack.stream, "seq": ack.seq},
            )
