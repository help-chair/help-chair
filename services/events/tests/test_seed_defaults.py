"""seed_defaults: siembra idempotente de matriz, modificadores, SLA P1–P4 y umbral por defecto,
sin pisar lo que la empresa editó salvo con --reset."""

from datetime import timedelta
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command
from rest_framework.test import APIClient

from events.models import (
    BusinessService,
    Event,
    EventType,
    ModifierField,
    PriorityMatrix,
    PriorityModifier,
    RecurrenceAction,
    RecurrencePolicy,
    SlaPolicy,
)
from events.priority_defaults import DEFAULT_MATRIX

pytestmark = pytest.mark.django_db

EXPECTED_SLA = {
    "P1": (15, 240),
    "P2": (30, 480),
    "P3": (120, 1440),
    "P4": (480, 4320),
}


def seed(**options):
    out = StringIO()
    call_command("seed_defaults", stdout=out, **options)
    return out.getvalue()


def global_sla():
    return {
        policy.priority: (policy.response_minutes, policy.resolution_minutes)
        for policy in SlaPolicy.objects.filter(service__isnull=True)
    }


def warning_threshold():
    return RecurrencePolicy.objects.get(event_type=EventType.WARNING, category="", service=None)


def snapshot():
    return {
        "matrix": PriorityMatrix.objects.count(),
        "modifiers": PriorityModifier.objects.count(),
        "sla": SlaPolicy.objects.count(),
        "recurrence": RecurrencePolicy.objects.count(),
    }


def test_a_new_stack_gets_every_default_value():
    output = seed()

    assert {(c.impact, c.urgency): c.priority for c in PriorityMatrix.objects.all()} == (
        DEFAULT_MATRIX
    )
    assert PriorityModifier.objects.count() == 3
    assert global_sla() == EXPECTED_SLA
    assert not SlaPolicy.objects.filter(uses_business_hours=True).exists()
    threshold = warning_threshold()
    assert (threshold.threshold_count, threshold.window_days) == (3, 7)
    assert (threshold.action, threshold.is_active) == (RecurrenceAction.CREATE_PROBLEM, True)
    assert {row.created_by_ref for row in SlaPolicy.objects.all()} == {"system"}
    assert "SLA: 4 políticas nuevas de 4" in output
    assert "Umbral: 1 política nueva de 1" in output


def test_running_it_several_times_does_not_duplicate_anything():
    seed()
    first = snapshot()

    output = seed()
    seed()

    assert snapshot() == first == {"matrix": 9, "modifiers": 3, "sla": 4, "recurrence": 1}
    assert "SLA: 0 políticas nuevas de 4" in output
    assert "Umbral: 0 política nueva de 1" in output


def test_it_keeps_what_the_company_already_edited():
    seed()
    PriorityMatrix.objects.filter(impact="LOW", urgency="LOW").update(priority="P3")
    PriorityModifier.objects.filter(code="servicio-critico").update(levels_delta=2)
    SlaPolicy.objects.filter(service__isnull=True, priority="P1").update(
        response_minutes=5, resolution_minutes=60
    )
    RecurrencePolicy.objects.update(threshold_count=10, window_days=30, is_active=False)

    seed()

    assert PriorityMatrix.objects.get(impact="LOW", urgency="LOW").priority == "P3"
    assert PriorityModifier.objects.get(code="servicio-critico").levels_delta == 2
    assert global_sla()["P1"] == (5, 60)
    threshold = warning_threshold()
    assert (threshold.threshold_count, threshold.window_days, threshold.is_active) == (
        10,
        30,
        False,
    )


def test_it_only_recreates_what_is_missing():
    seed()
    SlaPolicy.objects.filter(priority="P4").delete()
    PriorityMatrix.objects.filter(impact="HIGH", urgency="HIGH").delete()

    output = seed()

    assert global_sla()["P4"] == (480, 4320)
    assert PriorityMatrix.objects.get(impact="HIGH", urgency="HIGH").priority == "P1"
    assert "SLA: 1 políticas nuevas de 4" in output
    assert "Matriz: 1 celdas nuevas de 9" in output


def test_an_existing_warning_policy_is_not_duplicated_nor_overwritten():
    RecurrencePolicy.objects.create(event_type=EventType.WARNING, threshold_count=5, window_days=2)

    seed()

    threshold = warning_threshold()
    assert (threshold.threshold_count, threshold.window_days) == (5, 2)


def test_the_threshold_comes_from_the_settings(settings):
    settings.EVENT_RECURRENCE_DEFAULT = {"threshold_count": 4, "window_days": 14}

    seed()

    threshold = warning_threshold()
    assert (threshold.threshold_count, threshold.window_days) == (4, 14)


def test_reset_restores_the_seeded_rows_and_keeps_what_the_company_added():
    seed()
    service = BusinessService.objects.create(code="pagos", name="Pagos", importance="HIGH")
    SlaPolicy.objects.create(
        service=service, priority="P1", response_minutes=5, resolution_minutes=30
    )
    PriorityModifier.objects.create(
        code="seguridad",
        condition_field=ModifierField.EVENT_CATEGORY,
        condition_value="SECURITY",
        levels_delta=1,
    )
    RecurrencePolicy.objects.create(
        event_type=EventType.EXCEPTION, threshold_count=2, window_days=1
    )
    PriorityMatrix.objects.filter(impact="LOW", urgency="LOW").update(priority="P3")
    PriorityModifier.objects.filter(code="servicio-critico").update(levels_delta=2, is_active=False)
    SlaPolicy.objects.filter(service__isnull=True, priority="P2").update(
        response_minutes=1, resolution_minutes=2, uses_business_hours=True
    )
    RecurrencePolicy.objects.filter(event_type=EventType.WARNING).update(
        threshold_count=10, window_days=30, action=RecurrenceAction.WATCH_ALERT, is_active=False
    )
    before = snapshot()

    seed(reset=True)

    assert snapshot() == before
    assert PriorityMatrix.objects.get(impact="LOW", urgency="LOW").priority == "P4"
    critical = PriorityModifier.objects.get(code="servicio-critico")
    assert (critical.levels_delta, critical.is_active) == (1, True)
    assert global_sla() == EXPECTED_SLA
    assert not SlaPolicy.objects.filter(service__isnull=True, uses_business_hours=True).exists()
    threshold = warning_threshold()
    assert (
        threshold.threshold_count,
        threshold.window_days,
        threshold.action,
        threshold.is_active,
        threshold.updated_by_ref,
    ) == (3, 7, RecurrenceAction.CREATE_PROBLEM, True, "system")
    assert SlaPolicy.objects.get(service=service).response_minutes == 5
    assert PriorityModifier.objects.filter(code="seguridad").exists()
    assert RecurrencePolicy.objects.filter(event_type=EventType.EXCEPTION).exists()


def test_reset_on_an_empty_stack_creates_everything():
    seed(reset=True)

    assert snapshot() == {"matrix": 9, "modifiers": 3, "sla": 4, "recurrence": 1}


def test_after_seeding_new_events_get_priority_and_due_dates():
    seed()

    response = APIClient().post(
        "/api/v1/events",
        {
            "origin": "SYSTEM",
            "title": "Base de datos caída",
            "message": "Sin conexión",
            "impact": "HIGH",
            "urgency": "HIGH",
        },
        format="json",
    )

    assert response.status_code == 201
    event = Event.objects.get(pk=response.json()["id"])
    assert event.priority == "P1"
    assert event.response_due_at - event.first_seen_at == timedelta(minutes=15)
    assert event.resolution_due_at - event.first_seen_at == timedelta(minutes=240)


def test_after_seeding_a_repeated_warning_reaches_problems():
    seed()
    body = {"origin": "SYSTEM", "event_type": "WARNING", "title": "Disco", "message": "85 %"}

    for _ in range(3):
        response = APIClient().post("/api/v1/events", body, format="json")

    event = Event.objects.get(pk=response.json()["id"])
    assert event.occurrence_count == 3
    assert event.recurrence_action == RecurrenceAction.CREATE_PROBLEM
    assert list(event.routings.values_list("destination", "rule_code")) == [("PROBLEMS", "R7")]


def test_make_seed_runs_seed_defaults():
    makefile = (Path(__file__).resolve().parents[1] / "Makefile").read_text(encoding="utf-8")
    seed_target = makefile.split("\nseed:", 1)[1].split("\n\n", 1)[0]

    assert "manage.py seed_defaults" in seed_target
