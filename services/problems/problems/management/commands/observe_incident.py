"""Ingesta offline explícita; no es un consumidor autenticado de broker."""

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from recurrence.cli import company, load_message, required
from recurrence.observations import ingest


class Command(BaseCommand):
    help = "Importa una observación de ensayo verificada por un operador confiable."

    def add_arguments(self, parser):
        parser.add_argument("message")
        parser.add_argument("--verified-input", action="store_true")

    def handle(self, *args, **options):
        try:
            if not options["verified_input"]:
                raise ValueError
            outcome = ingest(
                load_message(options["message"]),
                company_ref=company(),
                producer=required("PATTERNS_PRODUCER"),
                received_at=timezone.now(),
            )
        except Exception:
            raise CommandError("Observation rejected; details suppressed.") from None
        self.stdout.write(outcome)
