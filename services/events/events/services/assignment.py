from django.conf import settings
from django.db import transaction

from ..models import EventNotification, EventState, Priority
from .lifecycle import TransitionValidationError
from .priority import resolve_sla


@transaction.atomic
def ensure_assignment_sla(event):
    """Calcula el SLA desde first_seen_at o falla si no hay política aplicable."""
    if event.sla_policy_id and event.response_due_at and event.resolution_due_at:
        return event  # el SLA se fijó al crear: editar la política no mueve eventos existentes
    priority = event.priority
    policy, response_due_at, resolution_due_at = resolve_sla(
        event.service, priority, event.first_seen_at
    )

    if policy is None:
        priority = settings.EVENTS_DEFAULT_ASSIGNMENT_SLA_PRIORITY
        if priority not in Priority.values:
            raise TransitionValidationError(
                {"sla_policy": "La prioridad de respaldo del SLA no es válida."}
            )
        policy, response_due_at, resolution_due_at = resolve_sla(
            event.service, priority, event.first_seen_at
        )

    if policy is None or response_due_at is None or resolution_due_at is None:
        raise TransitionValidationError(
            {"sla_policy": "No hay una política SLA aplicable ni una política global de respaldo."}
        )

    event.priority = priority
    event.sla_policy = policy
    event.response_due_at = response_due_at
    event.resolution_due_at = resolution_due_at
    event.save(
        update_fields=[
            "priority",
            "sla_policy",
            "response_due_at",
            "resolution_due_at",
            "updated_at",
        ]
    )
    return event


def create_assignment_notification(event):
    if event.state != EventState.ASSIGNED:
        return None
    if not event.sla_policy_id or not event.response_due_at or not event.resolution_due_at:
        raise TransitionValidationError(
            {"sla_policy": "No se puede notificar una asignación sin SLA calculado."}
        )
    return EventNotification.objects.create(
        event=event,
        recipient_ref=event.reporter_ref or None,
        state=event.state,
        response_due_at=event.response_due_at,
        resolution_due_at=event.resolution_due_at,
    )
