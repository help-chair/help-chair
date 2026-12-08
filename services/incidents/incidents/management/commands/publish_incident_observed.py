"""Publica en NATS JetStream los `incident.observed` pendientes del outbox.

    python manage.py publish_incident_observed              # una pasada (CronJob o a mano)
    python manage.py publish_incident_observed --loop 5     # worker permanente (Helm)

En modo `--loop` un broker caído no detiene el proceso: los mensajes siguen pendientes en la
base de datos y se reintenta en la siguiente vuelta. SIGTERM termina la vuelta en curso.
"""

import logging
import signal
import threading

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from incidents.messaging.publisher import (
    BrokerUnavailable,
    JetStreamPublisher,
    StreamConfigurationError,
)
from incidents.messaging.relay import TransientPublishError, drain

logger = logging.getLogger(__name__)
BROKER_ERRORS = (BrokerUnavailable, StreamConfigurationError, TransientPublishError)


class Command(BaseCommand):
    help = "Publica notificaciones incident.observed pendientes."

    def add_arguments(self, parser):
        parser.add_argument("--url", default=None)
        parser.add_argument("--batch", type=int, default=None)
        parser.add_argument("--max-attempts", type=int, default=None)
        parser.add_argument(
            "--loop",
            type=int,
            default=0,
            metavar="SEGUNDOS",
            help="Repite cada N segundos hasta recibir SIGTERM (0 = una sola pasada).",
        )

    def handle(self, *args, **options):
        if not options["url"] and not settings.BROKER_URL:
            raise CommandError("Define BROKER_URL para publicar mensajes.")
        if not settings.INCIDENT_OUTBOX_SUBJECT:
            raise CommandError("Define INCIDENT_OUTBOX_SUBJECT.")
        if not settings.INCIDENT_OUTBOX_STREAM:
            raise CommandError("Define INCIDENT_OUTBOX_STREAM.")
        interval = options["loop"]
        if interval < 0:
            raise CommandError("--loop debe ser 0 o positivo.")

        if not interval:
            try:
                result = self._drain(options)
            except BROKER_ERRORS as error:
                raise CommandError(
                    "Broker no disponible; los mensajes siguen pendientes."
                ) from error
            self._report(result)
            return

        stop = threading.Event()
        for name in ("SIGTERM", "SIGINT"):
            if hasattr(signal, name):
                signal.signal(getattr(signal, name), lambda *_: stop.set())
        logger.info("incident_outbox_relay_started", extra={"interval": interval})
        while not stop.is_set():
            try:
                result = self._drain(options)
            except BROKER_ERRORS:
                logger.warning("incident_outbox_broker_unavailable")
            except Exception:  # noqa: BLE001 - el worker sigue vivo ante un fallo puntual
                logger.exception("incident_outbox_relay_failed")
            else:
                if any(result.values()):
                    logger.info("incident_outbox_relay", extra=result)
            stop.wait(interval)

    def _drain(self, options):
        with JetStreamPublisher(options["url"]) as publisher:
            return drain(
                publisher,
                batch_size=options["batch"],
                max_attempts=options["max_attempts"],
            )

    def _report(self, result):
        self.stdout.write(
            f"Publicados: {result['published']} · "
            f"reintentados: {result['retried']} · fallidos: {result['failed']}"
        )
