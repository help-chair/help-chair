"""Registro de eventos: clasificación, huella, deduplicación, prioridad, SLA y reglas 1, 2 y 3."""

import logging

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from ..models import (
    ActorType,
    ChangeType,
    ClosureCode,
    Event,
    EventCategory,
    EventOccurrence,
    EventState,
    EventType,
    MatchKind,
)
from ..outbox.messages import enqueue_state_changed, enqueue_threshold_reached
from .classification import (
    classify_event_type,
    lookup_recurrence,
    resolve_recurrence,
    watch_warning,
)
from .deduplication import (
    find_fuzzy_match,
    find_open_event_by_fingerprint,
    similar_event_count,
)
from .dispatch import schedule_dispatch
from .fingerprint import compute_fingerprint
from .kb_response import try_auto_response
from .lifecycle import auto_close_informational, record_history
from .priority import (
    PriorityContext,
    priority_context,
    resolve_priority,
    resolve_priority_from_base,
    resolve_sla,
)
from .routing import RULE_TO_MODEL_TYPE, dispatch_security_event, security_rule_decision

logger = logging.getLogger(__name__)


def _log_registration_result(event, result: str) -> None:
    logger.info(
        "event_registration_result",
        extra={
            "event_id": str(event.pk),
            "event_type": event.event_type,
            "result": result,
        },
    )


def _resolve_policy_source(event, recurrence) -> str:
    if recurrence.source != "snapshot":
        return recurrence.source
    live = lookup_recurrence(
        event_type=event.event_type,
        category=event.category,
        service_id=event.service_id,
    )
    return live.source


def _watch_and_enqueue_threshold(event, *, occurrence, occurred_at) -> None:
    if event.event_type != EventType.WARNING:
        return

    recurrence = resolve_recurrence(event)
    counted_at = timezone.now()
    current_count = similar_event_count(event, window_days=recurrence.window_days, now=counted_at)
    previous_count = similar_event_count(
        event,
        window_days=recurrence.window_days,
        now=counted_at,
        exclude_occurrence_id=occurrence.pk,
    )
    result = watch_warning(
        event,
        previous_count=previous_count,
        current_count=current_count,
        recurrence=recurrence,
    )
    if result and result.alert_raised:
        enqueue_threshold_reached(
            event,
            occurrence_count=current_count,
            threshold_count=recurrence.threshold_count,
            window_days=recurrence.window_days,
            policy=_resolve_policy_source(event, recurrence),
            occurred_at=occurred_at,
        )


def _add_occurrence(
    event, *, event_dt, payload, ingestion_key, kind, similarity=None, actor_ref=""
) -> Event:
    """Suma una ocurrencia a un evento abierto, recalcula la prioridad y aplica la regla 3."""
    occurrence = EventOccurrence.objects.create(
        event=event,
        occurred_at=event_dt,
        fingerprint=event.fingerprint,
        match_kind=kind,
        similarity=similarity,
        payload=payload,
        ingestion_key=ingestion_key or "",
    )
    event.occurrence_count += 1
    event.last_seen_at = max(event.last_seen_at, event_dt)
    event.first_seen_at = min(event.first_seen_at, event_dt)
    if ingestion_key:
        stored_payload = dict(event.payload or {})
        stored_payload["_ingestion_key"] = ingestion_key
        event.payload = stored_payload
    update_fields = [
        "occurrence_count",
        "last_seen_at",
        "first_seen_at",
        "payload",
        "updated_at",
    ]

    # Más ocurrencias pueden subir la prioridad (modificador OCCURRENCE_COUNT).
    old_priority = event.priority
    result = (
        resolve_priority_from_base(event.base_priority, priority_context(event))
        if event.base_priority
        else None
    )
    new_priority = result.priority.value if result and result.priority else old_priority
    if new_priority != old_priority and result:
        event.priority = new_priority
        update_fields.append("priority")
    event.save(update_fields=update_fields)

    if new_priority != old_priority:
        record_history(
            event,
            change_type=ChangeType.PRIORITY_CHANGE,
            actor_type=ActorType.SYSTEM,
            actor_ref=actor_ref,
            field_name="priority",
            old_value=old_priority or None,
            new_value=new_priority,
            description="Prioridad recalculada por recurrencia",
            metadata={"priority": result.as_metadata()},
        )
    if kind == MatchKind.FUZZY:
        record_history(
            event,
            change_type=ChangeType.SYSTEM,
            actor_type=ActorType.RULE,
            actor_ref="dedup",
            description=f"Ocurrencia fusionada por similitud ({similarity:.3f})",
            metadata={"match_kind": kind, "similarity": similarity},
        )
    _watch_and_enqueue_threshold(event, occurrence=occurrence, occurred_at=event_dt)
    schedule_dispatch(event.pk)  # si cruzó el umbral, la regla 7 lo enruta a Problemas
    return event


@transaction.atomic
def register_event(
    validated_data: dict,
    actor_ref: str = "",
    *,
    security_exception: bool = False,
    reporter_ref: str | None = None,
    kb_token: str | None = None,
) -> tuple[Event, bool]:
    """Registra un evento. Devuelve (evento, creado). creado=False si fue un duplicado.

    kb_token es el JWT del usuario que reporta; sin él no se consulta la KB (regla 2).
    """
    now = timezone.now()
    event_dt = validated_data.get("occurred_at") or now
    clean_payload = dict(validated_data.get("payload") or {})
    ingestion_key = validated_data.get("ingestion_key")

    if ingestion_key:
        existing = (
            Event.objects.filter(
                Q(payload___ingestion_key=ingestion_key)
                | Q(occurrences__ingestion_key=ingestion_key)
            )
            .distinct()
            .first()
        )
        if existing:
            _log_registration_result(existing, "duplicate")
            return existing, False

    service = validated_data.get("service")
    source = validated_data.get("source")
    category = validated_data.get("category") or EventCategory.GENERAL
    # El tipo se clasifica antes de la huella, porque la huella lo incluye.
    event_type = classify_event_type(
        origin=validated_data["origin"],
        declared=validated_data.get("event_type"),
        payload=clean_payload,
    )
    security_decision = security_rule_decision(
        origin=validated_data["origin"],
        event_type=event_type,
        category=category,
        action_required=validated_data.get("action_required", True),
        security_exception=security_exception,
    )
    if security_decision is not None:
        event_type = RULE_TO_MODEL_TYPE[security_decision.event_type]
    fingerprint = compute_fingerprint(
        event_type=event_type,
        origin=validated_data["origin"],
        source_name=source.name if source else None,
        service_code=service.code if service else None,
        title=validated_data["title"],
        message=validated_data["message"],
    )

    def merge(open_event, kind, similarity=None):
        event = _add_occurrence(
            open_event,
            event_dt=event_dt,
            payload=clean_payload,
            ingestion_key=ingestion_key,
            kind=kind,
            similarity=similarity,
            actor_ref=actor_ref,
        )
        dispatch_security_event(event, security_exception=security_exception)
        _log_registration_result(event, "duplicate")
        return event

    # Etapa 1: misma huella en un evento abierto. Etapa 2 (opcional): similitud.
    open_event = find_open_event_by_fingerprint(fingerprint)
    if open_event:
        return merge(open_event, MatchKind.EXACT), False
    fuzzy = find_fuzzy_match(
        event_type=event_type,
        origin=validated_data["origin"],
        category=category,
        source=source,
        service=service,
        title=validated_data["title"],
        message=validated_data["message"],
        event_dt=event_dt,
    )
    if fuzzy:
        return merge(fuzzy.event, fuzzy.kind, fuzzy.similarity), False

    impact = validated_data.get("impact") or ""
    urgency = validated_data.get("urgency") or ""
    priority_result = resolve_priority(
        impact,
        urgency,
        PriorityContext(
            service_importance=service.importance if service else None,
            category=category,
            event_type=event_type,
            occurrence_count=1,
        ),
    )
    priority = priority_result.priority.value if priority_result.priority else ""
    sla_policy, response_due_at, resolution_due_at = resolve_sla(service, priority, event_dt)

    stored_payload = dict(clean_payload)
    if ingestion_key:
        stored_payload["_ingestion_key"] = ingestion_key

    recurrence = lookup_recurrence(
        event_type=event_type,
        category=category,
        service_id=service.id if service else None,
    )

    try:
        with transaction.atomic():  # savepoint: un IntegrityError no rompe la transacción externa
            event = Event.objects.create(
                origin=validated_data["origin"],
                event_type=event_type,
                category=category,
                title=validated_data["title"],
                message=validated_data["message"],
                payload=stored_payload,
                service=service,
                source=source,
                impact=impact,
                urgency=urgency,
                priority=priority,
                base_priority=priority_result.base.value if priority_result.base else None,
                state=EventState.NEW,
                action_required=validated_data.get("action_required", True),
                fingerprint=fingerprint,
                occurrence_count=1,
                first_seen_at=event_dt,
                last_seen_at=event_dt,
                reporter_ref=reporter_ref or validated_data.get("reporter_ref") or "",
                sla_policy=sla_policy,
                response_due_at=response_due_at,
                resolution_due_at=resolution_due_at,
                recurrence_threshold=recurrence.threshold_count,
                recurrence_window_days=recurrence.window_days,
                recurrence_action=recurrence.action,
                closed_at=None,
                created_by_ref=actor_ref,
                updated_by_ref=actor_ref,
            )
    except IntegrityError:
        # Carrera: otra petición creó el evento abierto con esta huella entre la consulta y el
        # INSERT (restricción uq_event_open_fingerprint). Se cuenta como una ocurrencia más.
        open_event = find_open_event_by_fingerprint(fingerprint)
        if open_event is None:
            raise
        return merge(open_event, MatchKind.EXACT), False

    occurrence = EventOccurrence.objects.create(
        event=event,
        occurred_at=event_dt,
        fingerprint=fingerprint,
        match_kind=MatchKind.NEW,
        payload=clean_payload,
        ingestion_key=ingestion_key or "",
    )
    record_history(
        event,
        change_type=ChangeType.SYSTEM,
        actor_type=ActorType.SYSTEM,
        actor_ref=actor_ref,
        to_state=EventState.NEW,
        description="Evento registrado",
        metadata={"priority": priority_result.as_metadata()} if priority else {},
    )
    enqueue_state_changed(  # alta: from_state nulo -> NEW, en la misma transacción
        event,
        from_state=None,
        to_state=EventState.NEW,
        actor_type=ActorType.SYSTEM,
        actor_ref=actor_ref,
        changed_at=event.created_at,
    )
    event = auto_close_informational(event)  # regla 1: informativo de sistema sin acción
    _watch_and_enqueue_threshold(event, occurrence=occurrence, occurred_at=event_dt)
    dispatch_security_event(event, security_exception=security_exception)
    if not try_auto_response(event, user_token=kb_token):
        schedule_dispatch(event.pk)  # reglas 4 a 9: no hace nada si el evento ya se cerró (R1)
    result = (
        "auto_closed"
        if event.state == EventState.CLOSED and event.closure_code == ClosureCode.AUTO_LOGGED
        else "created"
    )
    _log_registration_result(event, result)
    return event, True
