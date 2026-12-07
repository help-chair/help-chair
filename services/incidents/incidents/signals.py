"""Receptores de señales: historial de cambios (#125) y notificaciones por correo."""

from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from . import notifications
from .models import TRACKED_FIELDS, Escalation, Incident, IncidentHistory, Status

SYSTEM_ACTOR = "sistema"


@receiver(pre_save, sender=Incident)
def capture_previous_state(sender, instance, **kwargs):
    """Guarda los valores previos antes de guardar, para comparar después."""
    instance._previous_values = {}
    if instance.pk:
        previous = Incident.objects.filter(pk=instance.pk).values(*TRACKED_FIELDS).first()
        if previous:
            instance._previous_values = previous


@receiver(post_save, sender=Incident)
def record_history_and_notify(sender, instance, created, **kwargs):
    """Crea una entrada de historial por campo que cambió y avisa los hitos al reportante."""
    if created:
        notifications.notify_created(instance)
        return

    previous = getattr(instance, "_previous_values", {})
    changed_by = getattr(instance, "_changed_by", None) or SYSTEM_ACTOR
    entries = []
    for field in TRACKED_FIELDS:
        if field not in previous:
            continue
        old_value = previous[field]
        new_value = getattr(instance, field)
        if old_value != new_value:
            entries.append(
                IncidentHistory(
                    incident=instance,
                    changed_by=changed_by[:64],
                    field_name=field,
                    old_value=str(old_value) if old_value is not None else None,
                    new_value=str(new_value) if new_value is not None else None,
                )
            )
    if entries:
        IncidentHistory.objects.bulk_create(entries)

    if previous.get("status") != Status.RESOLVED and instance.status == Status.RESOLVED:
        notifications.notify_resolved(instance)


@receiver(post_save, sender=Escalation)
def notify_escalation(sender, instance, created, **kwargs):
    if created:
        notifications.notify_escalated(instance.incident, instance)
