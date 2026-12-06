"""Escribe `incident.observed` en el outbox al crear un incidente (misma transacción)."""

from django.db.models.signals import post_save
from django.dispatch import receiver

from ..models import Incident
from .messages import enqueue_observed


@receiver(post_save, sender=Incident, dispatch_uid="incident_observed_outbox")
def enqueue_on_create(sender, instance, created, raw=False, **kwargs):
    if created and not raw:  # raw = loaddata: los datos de ejemplo no se publican
        enqueue_observed(instance)
