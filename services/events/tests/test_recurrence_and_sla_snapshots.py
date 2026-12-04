import pytest

from events.models import PriorityMatrix, RecurrenceAction, RecurrencePolicy, SlaPolicy
from events.services import dispatch, register_event
from events.services.assignment import ensure_assignment_sla
from events.services.classification import resolve_recurrence
from tests.factories import make_event

pytestmark = pytest.mark.django_db

DATA = {"origin": "SYSTEM", "event_type": "WARNING", "message": "x"}


def test_editing_a_recurrence_policy_only_affects_new_events():
    policy = RecurrencePolicy.objects.create(
        event_type="WARNING", threshold_count=3, window_days=7, action="CREATE_PROBLEM"
    )
    old, _ = register_event({**DATA, "title": "Disco lleno"})
    policy.threshold_count = 10
    policy.save()

    old.refresh_from_db()
    assert resolve_recurrence(old).threshold_count == 3
    new, _ = register_event({**DATA, "title": "Memoria alta"})
    assert resolve_recurrence(new).threshold_count == 10


def test_editing_an_sla_policy_does_not_move_existing_due_dates():
    PriorityMatrix.objects.create(impact="HIGH", urgency="HIGH", priority="P1")
    sla = SlaPolicy.objects.create(priority="P1", response_minutes=10, resolution_minutes=60)
    event, _ = register_event(
        {**DATA, "title": "Pagos", "event_type": "EXCEPTION", "impact": "HIGH", "urgency": "HIGH"}
    )
    due = (event.response_due_at, event.resolution_due_at)
    assert due[0] is not None

    sla.response_minutes, sla.resolution_minutes = 5, 30
    sla.save()
    event = ensure_assignment_sla(event)
    assert (event.response_due_at, event.resolution_due_at) == due


def test_watch_alert_never_routes_to_problems():
    RecurrencePolicy.objects.create(
        event_type="WARNING", threshold_count=2, window_days=7, action=RecurrenceAction.WATCH_ALERT
    )
    event = make_event(event_type="WARNING", occurrence_count=5)
    assert dispatch.dispatch_event(event.pk, send=False) is None  # sigue en la regla 3


def test_create_problem_routes_to_problems_at_the_threshold():
    RecurrencePolicy.objects.create(
        event_type="WARNING", threshold_count=2, window_days=7, action="CREATE_PROBLEM"
    )
    event = make_event(event_type="WARNING", occurrence_count=2)
    routing = dispatch.dispatch_event(event.pk, send=False)
    assert (routing.destination, routing.rule_code) == ("PROBLEMS", "R7")
