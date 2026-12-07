"""Cálculo de prioridad y resolución del contexto y SLA de un evento."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import timedelta

from ..models import (
    ModifierField,
    Priority,
    PriorityMatrix,
    PriorityModifier,
    SlaPolicy,
)

PRIORITY_LEVELS: tuple[Priority, ...] = (
    Priority.CRITICAL,
    Priority.HIGH,
    Priority.MEDIUM,
    Priority.LOW,
)


class BusinessHoursNotConfiguredError(Exception):
    """La política requiere horario laboral y aún no hay calendario configurado."""


def compute_sla_due_dates(policy: SlaPolicy, base_dt):
    """Calcula (response_due_at, resolution_due_at) desde `base_dt` para una política."""
    if policy.uses_business_hours:
        # Pendiente de calendario laboral por empresa: evita calcular como 24x7
        # y ocultar que la política pedía horario hábil.
        raise BusinessHoursNotConfiguredError(
            "La política SLA tiene uses_business_hours=True "
            "pero no hay horario laboral configurado."
        )
    return (
        base_dt + timedelta(minutes=policy.response_minutes),
        base_dt + timedelta(minutes=policy.resolution_minutes),
    )


@dataclass(frozen=True)
class PriorityContext:
    service_importance: str | None = None
    category: str | None = None
    event_type: str | None = None
    occurrence_count: int = 1


@dataclass(frozen=True)
class PriorityResult:
    base: Priority | None
    priority: Priority | None
    levels: int = 0
    applied: tuple[str, ...] = field(default_factory=tuple)

    def as_metadata(self) -> dict:
        return {
            "base": self.base.value if self.base else None,
            "priority": self.priority.value if self.priority else None,
            "levels": self.levels,
            "modifiers": list(self.applied),
        }


def apply_levels(base: str, levels: int) -> Priority:
    index = PRIORITY_LEVELS.index(Priority(base)) - levels
    return PRIORITY_LEVELS[min(max(index, 0), len(PRIORITY_LEVELS) - 1)]


def modifier_applies(modifier: PriorityModifier, context: PriorityContext) -> bool:
    value = modifier.condition_value
    match modifier.condition_field:
        case ModifierField.SERVICE_IMPORTANCE:
            return context.service_importance == value
        case ModifierField.EVENT_CATEGORY:
            return context.category == value
        case ModifierField.EVENT_TYPE:
            return context.event_type == value
        case ModifierField.OCCURRENCE_COUNT:
            return value.isdigit() and context.occurrence_count >= int(value)
    return False


def compute_priority(
    base: str | None,
    modifiers: Iterable[PriorityModifier],
    context: PriorityContext,
) -> PriorityResult:
    if not base:
        return PriorityResult(base=None, priority=None)
    applied = [m for m in modifiers if m.is_active and modifier_applies(m, context)]
    levels = sum(m.levels_delta for m in applied)
    return PriorityResult(
        base=Priority(base),
        priority=apply_levels(base, levels),
        levels=levels,
        applied=tuple(m.code for m in applied),
    )


def resolve_priority(impact: str, urgency: str, context: PriorityContext) -> PriorityResult:
    if not (impact and urgency):
        return PriorityResult(base=None, priority=None)
    base = (
        PriorityMatrix.objects.filter(impact=impact, urgency=urgency)
        .values_list("priority", flat=True)
        .first()
    )
    return resolve_priority_from_base(base, context)


def resolve_priority_from_base(base: str | None, context: PriorityContext) -> PriorityResult:
    """Calcula los modificadores sobre una base guardada, sin consultar la matriz vigente."""
    modifiers = PriorityModifier.objects.filter(is_active=True).order_by("code")
    return compute_priority(base, modifiers, context)


def priority_context(event) -> PriorityContext:
    """Contexto del motor de prioridad a partir del estado actual del evento."""
    return PriorityContext(
        service_importance=event.service.importance if event.service else None,
        category=event.category,
        event_type=event.event_type,
        occurrence_count=event.occurrence_count,
    )


def resolve_sla(service, priority, base_dt):
    """(política, vence respuesta, vence resolución). La del servicio gana a la general."""
    if not priority or base_dt is None:
        return None, None, None
    policy = None
    if service:
        policy = SlaPolicy.objects.filter(service=service, priority=priority).first()
    if not policy:
        policy = SlaPolicy.objects.filter(service__isnull=True, priority=priority).first()
    if not policy:
        return None, None, None
    response_due_at, resolution_due_at = compute_sla_due_dates(policy, base_dt)
    return policy, response_due_at, resolution_due_at
