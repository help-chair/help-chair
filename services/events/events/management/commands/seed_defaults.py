"""Siembra los valores por defecto de una empresa para que un stack nuevo calcule prioridad y SLA.

Incluye lo de ``seed_priority`` (matriz impacto × urgencia y modificadores), los SLA globales
P1–P4 (24×7, en minutos corridos) y el umbral de recurrencia de las advertencias (regla 3), con los
valores de EVENT_THRESHOLD_DEFAULT y EVENT_WINDOW_DAYS_DEFAULT. Lo ejecutan ``make seed`` y el
initContainer de Helm después de ``migrate``.

Es idempotente y no pisa lo que la empresa ya editó: solo crea lo que falta. Con ``--reset``
restablece las filas que siembra este comando, sin borrar lo que la empresa agregó (SLA por
servicio, modificadores o políticas de recurrencia propias).
"""

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction

from events.models import EventType, RecurrenceAction, RecurrencePolicy, SlaPolicy
from events.priority_defaults import DEFAULT_SLA_MINUTES
from events.services.classification import DEFAULT_RECURRENCE

SYSTEM_REF = "system"


def default_recurrence() -> dict:
    """Umbral por defecto: el mismo que usa la regla 3 cuando no hay política."""
    values = {**DEFAULT_RECURRENCE, **getattr(settings, "EVENT_RECURRENCE_DEFAULT", {})}
    return {
        "threshold_count": values["threshold_count"],
        "window_days": values["window_days"],
        "action": RecurrenceAction.CREATE_PROBLEM,
        "is_active": True,
    }


def seed_sla_policies(*, reset: bool) -> int:
    """SLA globales (sin servicio) de P1 a P4. Devuelve cuántas políticas creó."""
    created_count = 0
    for priority, (response_minutes, resolution_minutes) in DEFAULT_SLA_MINUTES.items():
        values = {
            "response_minutes": response_minutes,
            "resolution_minutes": resolution_minutes,
            "uses_business_hours": False,
        }
        if reset:
            _, created = SlaPolicy.objects.update_or_create(
                service=None,
                priority=priority,
                defaults={**values, "updated_by_ref": SYSTEM_REF},
                create_defaults={**values, "created_by_ref": SYSTEM_REF},
            )
        else:
            _, created = SlaPolicy.objects.get_or_create(
                service=None,
                priority=priority,
                defaults={**values, "created_by_ref": SYSTEM_REF},
            )
        created_count += created
    return created_count


def seed_recurrence_policy(*, reset: bool) -> int:
    """Umbral de las advertencias sin categoría ni servicio. Devuelve 1 si lo creó."""
    scope = {"event_type": EventType.WARNING, "category": "", "service": None}
    values = default_recurrence()
    existing = RecurrencePolicy.objects.filter(**scope).order_by("id").first()
    if existing is None:
        RecurrencePolicy.objects.create(**scope, **values, created_by_ref=SYSTEM_REF)
        return 1
    if reset:
        for field, value in values.items():
            setattr(existing, field, value)
        existing.updated_by_ref = SYSTEM_REF
        existing.save(update_fields=[*values, "updated_by_ref", "updated_at"])
    return 0


class Command(BaseCommand):
    help = "Siembra la matriz, los modificadores, los SLA P1–P4 y el umbral por defecto."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Restablece los valores por defecto aunque la empresa los haya editado.",
        )

    @transaction.atomic
    def handle(self, *args, reset=False, **options):
        call_command("seed_priority", reset=reset, stdout=self.stdout, stderr=self.stderr)
        sla_created = seed_sla_policies(reset=reset)
        recurrence_created = seed_recurrence_policy(reset=reset)
        self.stdout.write(
            self.style.SUCCESS(
                f"SLA: {sla_created} políticas nuevas de {len(DEFAULT_SLA_MINUTES)}. "
                f"Umbral: {recurrence_created} política nueva de 1."
            )
        )
