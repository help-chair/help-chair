from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from incidents.messaging.publisher import (
    BrokerUnavailable,
    JetStreamPublisher,
    StreamConfigurationError,
)
from incidents.messaging.relay import TransientPublishError, drain


class Command(BaseCommand):
    help = "Publica notificaciones incident.observed pendientes."

    def add_arguments(self, parser):
        parser.add_argument("--url", default=None)
        parser.add_argument("--batch", type=int, default=None)
        parser.add_argument("--max-attempts", type=int, default=None)

    def handle(self, *args, **options):
        if not options["url"] and not settings.BROKER_URL:
            raise CommandError("Define BROKER_URL para publicar mensajes.")
        if not settings.INCIDENT_OUTBOX_SUBJECT:
            raise CommandError("Define INCIDENT_OUTBOX_SUBJECT.")
        if not settings.INCIDENT_OUTBOX_STREAM:
            raise CommandError("Define INCIDENT_OUTBOX_STREAM.")
        try:
            with JetStreamPublisher(options["url"]) as publisher:
                result = drain(
                    publisher,
                    batch_size=options["batch"],
                    max_attempts=options["max_attempts"],
                )
        except (BrokerUnavailable, StreamConfigurationError, TransientPublishError) as error:
            raise CommandError("Broker no disponible; los mensajes siguen pendientes.") from error

        self.stdout.write(
            f"Publicados: {result['published']} · "
            f"reintentados: {result['retried']} · fallidos: {result['failed']}"
        )
