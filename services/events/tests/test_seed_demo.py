from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db.models import Count

from events.models import (
    BusinessService,
    Event,
    EventCategory,
    EventHistory,
    EventOccurrence,
    EventRouting,
    EventSource,
    EventType,
    OutboxMessage,
    RecurrencePolicy,
    SlaPolicy,
)
from events.rules import evaluate
from events.services.dispatch import to_rule_event
from events.services.registration import register_event

pytestmark = pytest.mark.django_db

DEMO_PREFIX = "demo-events-v1-"


def seed(**options):
    output = StringIO()
    call_command("seed_demo", stdout=output, **options)
    return output.getvalue()


def event_for(scenario):
    return Event.objects.get(occurrences__ingestion_key=f"{DEMO_PREFIX}{scenario}-1")


def demo_snapshot():
    event_ids = Event.objects.filter(
        occurrences__ingestion_key__startswith=DEMO_PREFIX
    ).values_list("pk", flat=True)
    return {
        "services": tuple(
            BusinessService.objects.filter(code__startswith="demo-")
            .order_by("code")
            .values_list("code", "name", "description", "importance", "updated_at")
        ),
        "service_slas": tuple(
            SlaPolicy.objects.filter(service__code__startswith="demo-")
            .order_by("service__code", "priority")
            .values_list(
                "service__code",
                "priority",
                "response_minutes",
                "resolution_minutes",
                "updated_at",
            )
        ),
        "events": tuple(
            Event.objects.filter(pk__in=event_ids)
            .order_by("title", "id")
            .values_list("id", "state", "occurrence_count", "created_at", "updated_at")
        ),
        "occurrences": tuple(
            EventOccurrence.objects.filter(event_id__in=event_ids)
            .order_by("ingestion_key")
            .values_list("ingestion_key", "event_id", "fingerprint", "match_kind")
        ),
        "history_count": EventHistory.objects.filter(event_id__in=event_ids).count(),
        "routing": tuple(
            EventRouting.objects.filter(event_id__in=event_ids)
            .order_by("event_id", "destination")
            .values_list("event_id", "destination", "rule_code", "status")
        ),
        "outbox_count": OutboxMessage.objects.filter(aggregate_id__in=event_ids).count(),
    }


def test_seed_demo_creates_services_slas_rules_and_threshold_examples():
    output = seed()

    assert BusinessService.objects.filter(code__startswith="demo-").count() == 2
    assert SlaPolicy.objects.filter(service__code__startswith="demo-").count() == 8
    assert (
        RecurrencePolicy.objects.get(
            event_type=EventType.WARNING,
            category=EventCategory.GENERAL,
            service__code="demo-platform-core",
        ).threshold_count
        == 3
    )

    r1 = event_for("r1-informational")
    assert r1.state == "CLOSED"
    assert r1.history.filter(rule_code="R1").exists()

    r2 = event_for("r2-kb-solution")
    assert r2.kb_response.author_ref == "demo-kb-author"
    assert r2.history.filter(rule_code="R2").exists()

    recurrence = event_for("r7-recurrence")
    assert recurrence.occurrence_count == 3
    assert recurrence.occurrences.count() == 3
    assert recurrence.occurrences.values("fingerprint").annotate(n=Count("id")).count() == 1
    assert recurrence.last_seen_at - recurrence.first_seen_at <= timedelta(days=7)
    assert EventRouting.objects.filter(event=recurrence, rule_code="R7").exists()
    assert (
        OutboxMessage.objects.filter(
            aggregate_id=recurrence.pk, message_type="event.threshold_reached"
        ).count()
        == 1
    )

    recurrence.occurrence_count = 2
    assert evaluate(to_rule_event(recurrence)).rule == 3
    recurrence.occurrence_count = 3
    assert evaluate(to_rule_event(recurrence)).rule == 7

    assert event_for("r4-security").history.filter(rule_code="R4").exists()
    assert event_for("r5-catalog-request").history.filter(rule_code="R5").exists()
    assert EventRouting.objects.filter(event=event_for("r6-failure"), rule_code="R6").exists()
    assert event_for("r8-change").history.filter(rule_code="R8").exists()
    lifecycle = event_for("r9-lifecycle")
    assert lifecycle.state == "REOPENED"
    assert EventRouting.objects.filter(event=lifecycle, rule_code="R9").exists()
    assert list(
        lifecycle.history.filter(from_state__isnull=False)
        .exclude(from_state="")
        .order_by("id")
        .values_list("to_state", flat=True)
    ) == ["ASSIGNED", "IN_PROGRESS", "ON_HOLD", "IN_PROGRESS", "RESOLVED", "CLOSED", "REOPENED"]
    assert lifecycle.sla_policy.service_id == lifecycle.service_id
    assert lifecycle.response_due_at > lifecycle.first_seen_at
    assert lifecycle.resolution_due_at > lifecycle.response_due_at

    assert "Servicios demo: 2 creados, 0 reutilizados." in output
    assert "Registros de evento: 8 creados, 2 reutilizados" in output
    assert "ocurrencias: 10 creadas, 0 reutilizadas." in output


def test_seed_demo_is_idempotent_and_does_not_update_existing_demo_rows():
    seed()
    before = demo_snapshot()

    output = seed()

    assert demo_snapshot() == before
    assert "Servicios demo: 0 creados, 2 reutilizados." in output
    assert "Registros de evento: 0 creados, 10 reutilizados" in output
    assert "ocurrencias: 0 creadas, 10 reutilizadas." in output


def test_seed_demo_reset_restores_only_reserved_demo_data():
    unrelated_service = BusinessService.objects.create(
        code="customer-service",
        name="Servicio del cliente",
        importance="HIGH",
        description="No modificar",
    )
    unrelated_source = EventSource.objects.create(name="Customer source", kind="SERVICE")
    unrelated_event, _ = register_event(
        {
            "origin": "SYSTEM",
            "event_type": "INFORMATION",
            "category": "GENERAL",
            "title": "Evento de cliente",
            "message": "Conservar el registro ajeno.",
            "service": unrelated_service,
            "source": unrelated_source,
            "impact": "MEDIUM",
            "urgency": "MEDIUM",
            "action_required": True,
            "payload": {},
            "ingestion_key": "customer-event-1",
        }
    )
    seed()
    BusinessService.objects.filter(code="demo-platform-core").update(name="Nombre editado")
    SlaPolicy.objects.filter(service__code="demo-platform-core", priority="P1").update(
        response_minutes=1
    )
    RecurrencePolicy.objects.filter(service__code="demo-platform-core").update(
        threshold_count=9, window_days=30, is_active=False
    )

    output = seed(reset=True)

    unrelated_service.refresh_from_db()
    unrelated_event.refresh_from_db()
    assert (unrelated_service.name, unrelated_service.description) == (
        "Servicio del cliente",
        "No modificar",
    )
    assert unrelated_event.title == "Evento de cliente"
    assert EventOccurrence.objects.filter(ingestion_key="customer-event-1").exists()
    assert OutboxMessage.objects.filter(aggregate_id=unrelated_event.pk).exists()
    assert BusinessService.objects.get(code="demo-platform-core").name == (
        "Demo - Plataforma central"
    )
    assert (
        SlaPolicy.objects.get(service__code="demo-platform-core", priority="P1").response_minutes
        == 15
    )
    recurrence = RecurrencePolicy.objects.get(
        service__code="demo-platform-core",
        event_type=EventType.WARNING,
        category=EventCategory.GENERAL,
    )
    assert (recurrence.threshold_count, recurrence.window_days, recurrence.is_active) == (
        3,
        7,
        True,
    )
    assert Event.objects.filter(occurrences__ingestion_key__startswith=DEMO_PREFIX).count() == 10
    assert "Seed demo de Eventos completado." in output


def test_reset_does_not_claim_a_reserved_source_owned_by_another_record():
    source = EventSource.objects.create(
        name="Demo Events Seed - Platform",
        kind="USER_FORM",
        created_by_ref="other-team",
    )

    with pytest.raises(CommandError, match="ya pertenece a otro registro"):
        seed(reset=True)

    source.refresh_from_db()
    assert source.kind == "USER_FORM"
    assert source.created_by_ref == "other-team"
    assert not BusinessService.objects.filter(code="demo-platform-core").exists()


def test_reset_refuses_to_delete_a_demo_event_with_foreign_occurrences():
    seed()
    event = event_for("r7-recurrence")
    _, created = register_event(
        {
            "origin": event.origin,
            "event_type": event.event_type,
            "category": event.category,
            "title": event.title,
            "message": event.message,
            "service": event.service,
            "source": event.source,
            "impact": event.impact,
            "urgency": event.urgency,
            "action_required": event.action_required,
            "payload": {},
            "ingestion_key": "external-occurrence-1",
        }
    )
    assert not created

    with pytest.raises(CommandError, match="contiene ocurrencias ajenas"):
        seed(reset=True)

    event.refresh_from_db()
    assert event.occurrences.filter(ingestion_key="external-occurrence-1").exists()


def test_seed_demo_uses_r3_and_r7_for_separate_occurrences_of_one_fingerprint():
    seed()

    event = event_for("r7-recurrence")
    first_two = list(event.occurrences.order_by("ingestion_key")[:2])
    assert len(first_two) == 2
    assert first_two[0].fingerprint == first_two[1].fingerprint == event.fingerprint
    event.occurrence_count = 2
    assert evaluate(to_rule_event(event)).rule == 3
    event.refresh_from_db()
    assert event.occurrence_count == 3
    assert evaluate(to_rule_event(event)).rule == 7


def test_seed_demo_lifecycle_contains_an_sla_backed_assignment():
    seed()

    event = event_for("r9-lifecycle")
    assert event.state == "REOPENED"
    assert event.assigned_to_ref == "demo-agent"
    assert event.sla_policy.service_id == event.service_id
