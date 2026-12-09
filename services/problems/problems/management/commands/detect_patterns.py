"""Produce candidatos de recurrencia sin escribir problemas o vínculos."""

from django.core.management.base import BaseCommand, CommandError

from recurrence.cli import company, positive, private_result, required
from recurrence.detection import detect
from recurrence.validation import utc_timestamp


class Command(BaseCommand):
    help = "Evalúa N/T explícitos; escribe un resultado local privado, no problemas."

    def add_arguments(self, parser):
        parser.add_argument("--as-of", required=True)
        parser.add_argument("--output", required=True)

    def handle(self, *args, **options):
        try:
            result = detect(
                company_ref=company(),
                threshold=positive("PATTERNS_THRESHOLD"),
                window_days=positive("PATTERNS_WINDOW_DAYS"),
                policy=required("PATTERNS_POLICY"),
                as_of=utc_timestamp(options["as_of"]),
            )
            private_result(options["output"], result)
        except Exception:
            raise CommandError("Detection failed; details suppressed.") from None
        self.stdout.write(f"candidates={len(result['candidates'])}")
