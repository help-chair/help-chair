"""Launcher de scheduler: corte de ejecución UTC y contexto de stack explícito."""

from datetime import UTC

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from recurrence.cli import positive, required
from recurrence.validation import reference


class Command(BaseCommand):
    help = "Ejecuta registro transaccional (#41) con corte UTC generado, sin defaults N/T."

    def handle(self, *args, **options):
        try:
            # Importación diferida: sin PR389 integrado falla, nunca degrada a solo candidatos.
            from recurrence.registration import register

            company = reference(required("EMPRESA_ID"))
            threshold = positive("PATTERNS_THRESHOLD")
            window = positive("PATTERNS_WINDOW_DAYS")
            policy = required("PATTERNS_POLICY")
            cut = timezone.now().astimezone(UTC)
            with transaction.atomic(durable=True):
                result = register(
                    company_ref=company,
                    threshold=threshold,
                    window_days=window,
                    policy=policy,
                    as_of=cut,
                )
        except Exception:
            raise CommandError("Scheduled registration failed; details suppressed.") from None
        self.stdout.write(
            f"created={result['created']} linked={result['linked']} closed={result['closed']}"
        )
