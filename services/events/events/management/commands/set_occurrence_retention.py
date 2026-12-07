"""Aplica EVENT_OCCURRENCE_RETENTION_DAYS a la hypertable event_occurrence.

La migración 0013 crea la política de retención inicial; cuando la variable cambia, este comando
reemplaza la política (0 la quita y las ocurrencias se guardan sin límite). TimescaleDB borra los
chunks completos que superan la retención una vez al día.

Se niega, sin cambiar nada, si alguna RecurrencePolicy activa cuenta ocurrencias en una ventana
más larga que la retención, porque las ocurrencias que necesita ya no existirían. Solo funciona
sobre PostgreSQL con TimescaleDB.
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from events.models import RecurrencePolicy

TABLE = "event_occurrence"


def conflicting_policies(retention_days: int):
    """Políticas activas cuya ventana es más larga que la retención."""
    if not retention_days:
        return RecurrencePolicy.objects.none()
    return RecurrencePolicy.objects.filter(is_active=True, window_days__gt=retention_days).order_by(
        "id"
    )


class Command(BaseCommand):
    help = "Aplica EVENT_OCCURRENCE_RETENTION_DAYS a la hypertable event_occurrence."

    @transaction.atomic
    def handle(self, *args, **options):
        retention_days = settings.EVENT_OCCURRENCE_RETENTION_DAYS
        conflicts = [f"#{policy.id} {policy}" for policy in conflicting_policies(retention_days)]
        if conflicts:
            raise CommandError(
                f"La retención de {retention_days} días es menor que la ventana de estas "
                f"políticas activas: {'; '.join(conflicts)}. Reduce su ventana o desactívalas."
            )
        if connection.vendor != "postgresql":
            raise CommandError("set_occurrence_retention requiere PostgreSQL con TimescaleDB.")

        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM timescaledb_information.hypertables WHERE hypertable_name = %s",
                [TABLE],
            )
            if cursor.fetchone() is None:
                raise CommandError(
                    f"{TABLE} no es una hypertable; aplica las migraciones (0013) primero."
                )
            cursor.execute(
                "SELECT remove_retention_policy(%s::regclass, if_exists => true)", [TABLE]
            )
            if retention_days:
                cursor.execute(
                    "SELECT add_retention_policy("
                    "%s::regclass, drop_after => make_interval(days => %s))",
                    [TABLE, retention_days],
                )

        if retention_days:
            message = f"Retención de {TABLE}: {retention_days} días."
        else:
            message = f"Retención de {TABLE} desactivada: las ocurrencias se guardan sin límite."
        self.stdout.write(self.style.SUCCESS(message))
