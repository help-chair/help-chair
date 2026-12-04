"""Cambios de gestión sobre un evento: asignación, reclasificación y notas (PATCH)."""

from django.db import transaction
from django.utils import timezone

from ..models import TERMINAL_STATES, ActorType, ChangeType, EventState
from ..outbox.messages import enqueue_state_changed
from ..priority import resolve_priority, resolve_priority_from_base
from .assignment import create_assignment_notification, ensure_assignment_sla
from .classification import lookup_recurrence
from .dispatch import schedule_dispatch
from .lifecycle import EventConflict, assign_event, lock_event, record_history
from .priority import priority_context, resolve_sla


@transaction.atomic
def reclassify_event(
    event,
    *,
    category=None,
    impact=None,
    urgency=None,
    actor_type=ActorType.USER,
    actor_ref="",
):
    """Cambia categoría, impacto y/o urgencia. Recalcula la prioridad y el SLA.

    `None` = no cambiar. Cada cambio queda en el historial (CLASSIFICATION, PRIORITY_CHANGE).
    """
    event = lock_event(event)
    if event.state in TERMINAL_STATES:
        raise EventConflict(f"No se puede reclasificar un evento en estado {event.state}")

    wanted = {"category": category, "impact": impact, "urgency": urgency}
    changes = {k: v for k, v in wanted.items() if v is not None and v != getattr(event, k)}
    if not changes:
        return event

    old = {name: getattr(event, name) for name in changes}
    for name, value in changes.items():
        setattr(event, name, value)

    old_priority = event.priority
    priority_metadata = None
    if "impact" in changes or "urgency" in changes:
        result = resolve_priority(event.impact, event.urgency, priority_context(event))
        event.base_priority = result.base.value if result.base else None
    elif event.base_priority:
        result = resolve_priority_from_base(event.base_priority, priority_context(event))
    else:
        result = None

    new_priority = result.priority.value if result and result.priority else event.priority
    if result and result.priority:
        event.priority = new_priority
        priority_metadata = {"priority": result.as_metadata()}
        policy, response_due, resolution_due = resolve_sla(
            event.service, new_priority, event.first_seen_at
        )
        if policy:
            event.sla_policy = policy
            event.response_due_at = response_due
            event.resolution_due_at = resolution_due

    recurrence = lookup_recurrence(
        event_type=event.event_type, category=event.category, service_id=event.service_id
    )
    event.recurrence_threshold = recurrence.threshold_count
    event.recurrence_window_days = recurrence.window_days
    event.recurrence_action = recurrence.action

    event.updated_by_ref = actor_ref
    event.save()

    record_history(
        event,
        change_type=ChangeType.CLASSIFICATION,
        actor_type=actor_type,
        actor_ref=actor_ref,
        field_name="classification",
        old_value=old,
        new_value=changes,
        description="Reclasificación",
    )
    if event.priority != old_priority:
        record_history(
            event,
            change_type=ChangeType.PRIORITY_CHANGE,
            actor_type=actor_type,
            actor_ref=actor_ref,
            field_name="priority",
            old_value=old_priority or None,
            new_value=event.priority,
            description="Prioridad recalculada",
            metadata=priority_metadata or {},
        )
    return event


@transaction.atomic
def update_event(event, data: dict, *, actor_ref=""):
    """Aplica un PATCH validado: asignación, reclasificación y nota (en ese orden)."""
    from_state = event.state
    old_assignment = (event.assigned_to_ref, event.assigned_group_ref)
    if "assigned_to_ref" in data or "assigned_group_ref" in data:
        event = assign_event(
            event,
            assigned_to_ref=_clearable(data, "assigned_to_ref"),
            assigned_group_ref=_clearable(data, "assigned_group_ref"),
            actor_ref=actor_ref,
            enqueue_message=False,
        )
    if any(key in data for key in ("category", "impact", "urgency")):
        event = reclassify_event(
            event,
            category=data.get("category"),
            impact=data.get("impact"),
            urgency=data.get("urgency"),
            actor_ref=actor_ref,
        )
    if data.get("note"):
        record_history(
            event,
            change_type=ChangeType.NOTE,
            actor_type=ActorType.USER,
            actor_ref=actor_ref,
            description=data["note"],
        )
    assignment_changed = old_assignment != (
        event.assigned_to_ref,
        event.assigned_group_ref,
    )
    entered_assigned = from_state != event.state and event.state == EventState.ASSIGNED
    if event.state == EventState.ASSIGNED:
        event = ensure_assignment_sla(event)
    if entered_assigned or (from_state == EventState.ASSIGNED and assignment_changed):
        create_assignment_notification(event)
    if from_state != event.state:
        enqueue_state_changed(
            event,
            from_state=from_state,
            to_state=event.state,
            actor_type=ActorType.USER,
            actor_ref=actor_ref,
            changed_at=timezone.now(),
        )
    if any(key in data for key in ("category", "impact", "urgency")):
        schedule_dispatch(event.pk)
    return event


def _clearable(data, key):
    """No enviado -> None (sin cambio); null o "" -> "" (quitar); valor -> valor."""
    if key not in data:
        return None
    return data[key] or ""
