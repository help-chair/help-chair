"""Preparación administrada de JetStream con identidad distinta del worker."""

import asyncio

import nats
from django.core.management.base import BaseCommand, CommandError

from recurrence.consumer import configuration
from recurrence.provisioning import provision


async def run():
    context = configuration()
    client = nats.NATS()

    async def suppress(error):
        pass

    try:
        await client.connect(
            servers=[context.url],
            tls=context.tls,
            tls_handshake_first=True,
            allow_reconnect=False,
            connect_timeout=3,
            error_cb=suppress,
        )
        await provision(client.jetstream(), context)
    finally:
        await client.close()


class Command(BaseCommand):
    help = "Crea recursos JetStream ausentes y rechaza diferencias sin sobrescribirlos."

    def handle(self, *args, **options):
        try:
            asyncio.run(run())
        except Exception:
            raise CommandError("Observation provisioning failed; details suppressed.") from None
        self.stdout.write("Observation resources verified.")
