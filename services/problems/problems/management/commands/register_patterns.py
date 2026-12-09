"""Registra episodios desde proyección propia, sin aceptar JSON de candidatos."""

from django.core.management.base import BaseCommand, CommandError

from recurrence.cli import company, positive, required
from recurrence.registration import register
from recurrence.validation import utc_timestamp


class Command(BaseCommand):
    help = "Registra candidatos recalculados con empresa/política/N/T explícitos."

    def add_arguments(self, parser):
        parser.add_argument("--as-of", required=True)
        parser.add_argument("--verified-input", action="store_true")

    def handle(self, *args, **options):
        try:
            if not options["verified_input"]:
                raise ValueError
            result = register(
                company_ref=company(),
                threshold=positive("PATTERNS_THRESHOLD"),
                window_days=positive("PATTERNS_WINDOW_DAYS"),
                policy=required("PATTERNS_POLICY"),
                as_of=utc_timestamp(options["as_of"]),
            )
        except Exception:
            raise CommandError("Registration failed; details suppressed.") from None
        self.stdout.write(
            f"created={result['created']} linked={result['linked']} closed={result['closed']}"
        )
