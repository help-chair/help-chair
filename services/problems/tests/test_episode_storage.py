"""Garantías SQL de episodios; sin detector, ingesta, transporte ni API."""

from datetime import UTC, datetime

import pytest
from django.db import IntegrityError, connection, transaction
from django.db.models.deletion import ProtectedError

from recurrence.models import (
    EpisodeIncident,
    IncidentObservation,
    ProblemEpisode,
    RegisteredPattern,
)
from tests.factories import ProblemFactory, ProblemIncidentFactory

pytestmark = pytest.mark.django_db
NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)


def pattern(**changes):
    fields = {
        "company_ref": "empresa-sintetica-41",
        "policy": "politica-sintetica",
        "affected_service": "servicio-sintetico",
        "evaluated_through": NOW,
        "observed_through": NOW,
    }
    return RegisteredPattern.objects.create(**(fields | changes))


def episode(parent, **changes):
    fields = {
        "pattern": parent,
        "number": 1,
        "problem": ProblemFactory(),
        "opened_at": NOW,
        "opening_threshold": 2,
        "opening_window_days": 1,
    }
    return ProblemEpisode.objects.create(**(fields | changes))


def observation(ref="1"):
    return IncidentObservation.objects.create(
        company_ref="empresa-sintetica-41",
        incident_ref=ref,
        affected_service="servicio-sintetico",
        occurred_at=NOW,
        received_at=NOW,
        payload_digest="a" * 64,
    )


def membership(parent, **changes):
    fields = {
        "episode": parent,
        "observation": observation(),
        "link": ProblemIncidentFactory(problem=parent.problem, incident_id="1"),
    }
    return EpisodeIncident.objects.create(**(fields | changes))


def test_valid_graph_round_trips_without_changing_problem_or_observation():
    assert connection.vendor == "postgresql"
    parent = pattern()
    current = episode(parent)
    item = membership(current)
    current.refresh_from_db()
    item.refresh_from_db()
    assert current.pattern_id == parent.pk and current.problem.status == "registrado"
    assert (current.number, current.opening_threshold, current.opening_window_days) == (1, 2, 1)
    assert current.opened_at == NOW and current.closed_at is None
    assert item.link.problem_id == current.problem_id
    assert item.link.incident_id == item.observation.incident_ref == "1"
    assert str(parent) == f"Registered pattern {parent.pk}"
    assert str(current) == f"Problem episode {current.pk}"
    assert str(item) == f"Episode incident {item.pk}"


def test_pattern_identity_rejects_duplicate_without_overwriting():
    first = pattern()
    with pytest.raises(IntegrityError), transaction.atomic():
        pattern(evaluated_through=datetime(2026, 11, 26, tzinfo=UTC))
    first.refresh_from_db()
    assert first.evaluated_through == NOW and RegisteredPattern.objects.count() == 1


@pytest.mark.parametrize(
    "changes",
    [{"company_ref": "otra-empresa"}, {"policy": "otra-politica"}, {"affected_service": "otro"}],
)
def test_pattern_identity_separates_company_policy_and_service(changes):
    first, second = pattern(), pattern(**changes)
    assert first.pk != second.pk
    assert episode(first).number == episode(second).number == 1


def test_episode_number_is_unique_even_for_closed_episodes():
    parent = pattern()
    first = episode(parent, closed_at=NOW)
    with pytest.raises(IntegrityError), transaction.atomic():
        episode(parent, closed_at=NOW)
    assert ProblemEpisode.objects.get().pk == first.pk


def test_only_one_active_episode_per_pattern_but_closed_history_is_allowed():
    parent = pattern()
    old = episode(parent, closed_at=NOW)
    active = episode(parent, number=2)
    with pytest.raises(IntegrityError), transaction.atomic():
        episode(parent, number=3)
    assert list(parent.problemepisode_set.order_by("number")) == [old, active]


def test_problem_cannot_belong_to_two_patterns_or_episodes():
    first = episode(pattern())
    other = pattern(company_ref="otra-empresa")
    with pytest.raises(IntegrityError), transaction.atomic():
        episode(other, problem=first.problem)
    assert ProblemEpisode.objects.count() == 1


@pytest.mark.parametrize("duplicate", ["observation", "link"])
def test_membership_observation_and_link_each_have_one_owner(duplicate):
    first = episode(pattern())
    item = membership(first)
    second = episode(pattern(company_ref="otra-empresa"))
    fresh_observation = observation("2")
    fresh_link = ProblemIncidentFactory(problem=second.problem, incident_id="2")
    fields = {"episode": second, "observation": fresh_observation, "link": fresh_link}
    fields[duplicate] = getattr(item, duplicate)
    with pytest.raises(IntegrityError), transaction.atomic():
        EpisodeIncident.objects.create(**fields)
    assert EpisodeIncident.objects.get().pk == item.pk


@pytest.mark.parametrize("target", ["pattern", "problem", "episode", "observation", "link"])
def test_evidence_graph_protects_referenced_objects_from_deletion(target):
    parent = pattern()
    current = episode(parent)
    item = membership(current)
    objects = {
        "pattern": parent,
        "problem": current.problem,
        "episode": current,
        "observation": item.observation,
        "link": item.link,
    }
    with pytest.raises(ProtectedError), transaction.atomic():
        objects[target].delete()
    assert RegisteredPattern.objects.count() == ProblemEpisode.objects.count() == 1
    assert EpisodeIncident.objects.count() == IncidentObservation.objects.count() == 1
    assert objects[target].__class__.objects.filter(pk=objects[target].pk).exists()


def test_outer_rollback_removes_whole_new_graph():
    with pytest.raises(RuntimeError, match="synthetic rollback"), transaction.atomic():
        membership(episode(pattern()))
        raise RuntimeError("synthetic rollback")
    assert RegisteredPattern.objects.count() == ProblemEpisode.objects.count() == 0
    assert EpisodeIncident.objects.count() == IncidentObservation.objects.count() == 0
