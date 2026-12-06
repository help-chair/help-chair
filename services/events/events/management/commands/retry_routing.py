import logging
import signal
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from events.services.dispatch import requeue_triage, retry_pending
from events.services.kb_response import expire_surveys

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "Entrega las salidas pendientes a los servicios destino y cierra las encuestas "
        "vencidas de la regla 2 (una vez o en bucle)."
    )

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=50)
        parser.add_argument("--loop", action="store_true", help="Corre hasta recibir SIGTERM")
        parser.add_argument("--interval", type=float, default=5.0)
        parser.add_argument("--requeue-triage", action="store_true", help="Reencola TRIAGE y sale")

    def handle(self, *args, **options):
        if options["requeue_triage"]:
            self.stdout.write(f"Reencoladas: {requeue_triage()}")
            return
        if not options["loop"]:
            self.stdout.write(f"Reintentadas: {retry_pending(options['limit'])}")
            self.stdout.write(f"Encuestas vencidas: {expire_surveys(limit=options['limit'])}")
            return
        stop = False

        def request_stop(*_):
            nonlocal stop
            stop = True

        signal.signal(signal.SIGTERM, request_stop)
        signal.signal(signal.SIGINT, request_stop)
        while not stop:
            close_old_connections()
            try:
                handled = retry_pending(options["limit"])
                handled += expire_surveys(limit=options["limit"])
            except Exception:  # BD aún sin migrar, caída temporal, etc.: se vuelve a intentar
                logger.exception("retry_routing_failed")
                handled = 0
            if handled == 0:
                time.sleep(options["interval"])
