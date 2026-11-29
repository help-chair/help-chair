"""Entrada JetStream explícita; no activa permisos DRF ni infraestructura."""

import asyncio

from django.core.management.base import BaseCommand, CommandError

from recurrence.consumer import configuration, consume


class Command(BaseCommand):
    help = "Consume observaciones con mTLS y recursos/ACL provisionados por Plataforma."

    def handle(self, *args, **options):
        try:
            asyncio.run(consume(configuration()))
        except Exception:
            raise CommandError("Observation consumer failed; details suppressed.") from None
