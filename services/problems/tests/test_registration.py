"""Pruebas críticas de #41 sobre ingesta, detector y esquema canónicos PostgreSQL."""

import io
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier, Event
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import close_old_connections, connection, transaction

from problems.models import Problem, ProblemIncident
from recurrence.detection import POLICY
from recurrence.models import (
    EpisodeIncident,
    IncidentObservation,
    ProblemEpisode,
    RegisteredPattern,
)
from recurrence.observations import company_lock, ingest
from recurrence.registration import register
from recurrence.validation import ObservationError

NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)
COMPANY = "empresa-sintetica-41"
pytestmark = pytest.mark.django_db


def stamp(at):
    return at.isoformat().replace("+00:00", "Z")


def population(refs=("1", "2"), *, at=NOW, received=None, company=COMPANY, service="servicio"):
    for ref in refs:
        ingest(
            {
                "id": str(uuid4()),
                "type": "incident.observed",
                "version": 1,
                "origin": "incidents",
                "timestamp": stamp(at),
                "occurred_at": stamp(at),
                "payload": {
                    "company_ref": company,
                    "incident_ref": ref,
                    "created_at": stamp(at),
                    "affected_service": service,
                },
            },
            company_ref=company,
            producer="incidents",
            received_at=received or at,
        )


def execute(*, n=2, days=1, at=NOW, clock=None, company=COMPANY):
    with patch("django.utils.timezone.now", return_value=clock or at):
        return register(company_ref=company, threshold=n, window_days=days, as_of=at, policy=POLICY)


def counts():
    return tuple(
        model.objects.count()
        for model in (
            RegisteredPattern,
            ProblemEpisode,
            Problem,
            ProblemIncident,
            EpisodeIncident,
        )
    )


def test_threshold_replay_and_parameters_reuse_active_problem():
    population(("1",))
    assert execute()["created"] == 0
    population(("2", "3"))
    assert execute() == {"created": 1, "linked": 3, "closed": 0}
    assert execute() == {"created": 0, "linked": 0, "closed": 0}
    problem = Problem.objects.get()
    assert problem.origin == "patron" and problem.status == "registrado"
    assert problem.assignee_id == "" and problem.priority == "media"
    problem.status, problem.title = "resuelto", "Revisado por soporte"
    problem.save()
    population(("4",), at=NOW + timedelta(hours=1))
    assert execute(n=10, days=2, at=NOW + timedelta(hours=1))["linked"] == 1
    assert execute(n=1, days=3, at=NOW + timedelta(hours=2))["created"] == 0
    problem.refresh_from_db()
    assert problem.status == "resuelto" and problem.title == "Revisado por soporte"
    assert counts() == (1, 1, 1, 4, 4)


def test_company_service_identity_and_existing_manual_link():
    manual = Problem.objects.create(title="Manual", description="Investigación humana")
    population()
    population(company="otra-empresa")
    population(("3", "4"), service="otro-servicio")
    execute()
    execute(company="otra-empresa")
    assert counts() == (3, 3, 4, 6, 6)
    assert not ProblemEpisode.objects.filter(problem=manual).exists()
    for member in EpisodeIncident.objects.select_related("episode__pattern", "observation", "link"):
        assert member.observation.company_ref == member.episode.pattern.company_ref
        assert member.observation.affected_service == member.episode.pattern.affected_service
        assert member.link.problem_id == member.episode.problem_id
    episode = ProblemEpisode.objects.get(
        pattern__company_ref=COMPANY, pattern__affected_service="servicio"
    )
    link = ProblemIncident.objects.create(problem=episode.problem, incident_id="5")
    population(("5",))
    assert execute()["linked"] == 0
    assert EpisodeIncident.objects.get(observation__incident_ref="5").link_id == link.pk


def test_historical_cut_observes_real_close_and_only_new_evidence_opens_successor():
    population()
    execute()
    first = ProblemEpisode.objects.get()
    first.problem.status = "cerrado"
    first.problem.save()
    boundary = NOW + timedelta(days=10)
    assert execute(at=NOW + timedelta(days=1), clock=boundary)["closed"] == 1
    first.refresh_from_db()
    assert first.closed_at == boundary
    # Nuevos IDs antiguos, igualdad y recepción tardía NO son un nuevo episodio.
    population(("3",), at=NOW + timedelta(days=5), received=boundary)
    population(("4",), at=boundary)
    assert execute(days=30, at=boundary)["created"] == 0
    later = boundary + timedelta(hours=1)
    population(("5",), at=later)
    assert execute(at=later)["created"] == 0
    population(("6",), at=later)
    assert execute(at=later) == {"created": 1, "linked": 2, "closed": 0}
    assert execute(at=later)["created"] == 0
    successor = ProblemEpisode.objects.get(number=2)
    assert set(
        successor.episodeincident_set.values_list("observation__incident_ref", flat=True)
    ) == {"5", "6"}
    # Una reapertura antigua no se oculta aunque exista sucesor activo.
    first.problem.status = "en_analisis"
    first.problem.save()
    before = counts()
    with pytest.raises(ObservationError, match="closed-episode-reopened"):
        execute(at=later)
    assert counts() == before


@pytest.mark.parametrize("target", ["link", "membership"])
def test_partial_failure_rolls_back_problem_episode_links_and_evidence(target):
    population()
    manager, method = (
        (ProblemIncident.objects, "get_or_create")
        if target == "link"
        else (EpisodeIncident.objects, "create")
    )
    with patch.object(manager, method, side_effect=RuntimeError), pytest.raises(RuntimeError):
        execute()
    assert counts() == (0, 0, 0, 0, 0)
    assert IncidentObservation.objects.count() == 2
    with pytest.raises(RuntimeError), transaction.atomic():
        execute()
        raise RuntimeError
    assert counts() == (0, 0, 0, 0, 0)
    assert execute()["created"] == 1


def test_invalid_membership_fails_closed_without_reassigning_evidence():
    population()
    population(company="otra-empresa")
    execute()
    execute(company="otra-empresa")
    member = EpisodeIncident.objects.filter(observation__company_ref=COMPANY).first()
    other = ProblemEpisode.objects.get(pattern__company_ref="otra-empresa")
    EpisodeIncident.objects.filter(pk=member.pk).update(episode=other)
    before = counts()
    with pytest.raises(ObservationError, match="registration-evidence-conflict"):
        execute()
    assert counts() == before
    assert EpisodeIncident.objects.get(pk=member.pk).episode_id == other.pk


def test_time_guards_and_closure_watermark_rollback():
    population()
    with pytest.raises(ObservationError, match="future-registration-time"):
        execute(at=NOW + timedelta(hours=1), clock=NOW)
    assert counts() == (0, 0, 0, 0, 0)
    execute(clock=NOW + timedelta(hours=2))
    with pytest.raises(ObservationError, match="clock-regression"):
        execute(at=NOW + timedelta(hours=1))
    with pytest.raises(ObservationError, match="time-regression"):
        execute(at=NOW - timedelta(hours=1))
    problem = Problem.objects.get()
    problem.status = "cerrado"
    problem.save()
    with (
        patch.object(RegisteredPattern, "save", side_effect=RuntimeError),
        pytest.raises(RuntimeError),
    ):
        execute(at=NOW + timedelta(days=3))
    assert ProblemEpisode.objects.get().closed_at is None
    assert RegisteredPattern.objects.get().closed_through is None
    # Cierre se observa incluso después de desaparecer todos los candidatos.
    assert execute(at=NOW + timedelta(days=3))["closed"] == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("phase", ["first", "successor"])
def test_concurrent_first_registration_or_successor_creates_once(phase):
    assert connection.vendor == "postgresql"
    population()
    at = NOW
    if phase == "successor":
        execute()
        problem = Problem.objects.get()
        problem.status = "cerrado"
        problem.save()
        execute(at=NOW + timedelta(hours=1))
        at = NOW + timedelta(hours=2)
        population(("3", "4"), at=at)
    barrier = Barrier(2)

    def worker():
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            return register(
                company_ref=COMPANY, threshold=2, window_days=1, as_of=at, policy=POLICY
            )
        finally:
            close_old_connections()

    # timezone.now es global: un solo parche engloba ambos hilos. Parchearlo
    # por hilo permite que un contexto restaure el reloj mientras el otro opera.
    with (
        patch("django.utils.timezone.now", return_value=at),
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        outcomes = list(pool.map(lambda _: worker(), range(2)))
    assert sum(item["created"] for item in outcomes) == 1
    assert sum(item["linked"] for item in outcomes) == 2
    total = 2 if phase == "successor" else 1
    assert counts() == (1, total, total, 2 * total, 2 * total)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("kind", ["ingestion", "closure"])
def test_registration_waits_for_projection_or_problem_commit(kind):
    locked, release, attempted = Event(), Event(), Event()
    population(("1",))
    if kind == "closure":
        population(("2",))
        execute()

    def writer():
        close_old_connections()
        try:
            with transaction.atomic():
                if kind == "ingestion":
                    company_lock(COMPANY)
                    population(("2",))
                else:
                    problem = Problem.objects.select_for_update().get()
                    problem.status = "cerrado"
                    problem.save()
                locked.set()
                assert release.wait(10)
        finally:
            close_old_connections()

    def reader():
        close_old_connections()
        try:

            def signal(execute_sql, sql, params, many, context):
                if (kind == "ingestion" and "pg_advisory_xact_lock" in sql) or (
                    kind == "closure" and "FOR UPDATE" in sql
                ):
                    attempted.set()
                return execute_sql(sql, params, many, context)

            with connection.execute_wrapper(signal):
                return execute(at=NOW + timedelta(hours=1))
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        writing = pool.submit(writer)
        assert locked.wait(10)
        reading = pool.submit(reader)
        try:
            assert attempted.wait(10) and not reading.done()
        finally:
            release.set()
        writing.result(timeout=15)
        result = reading.result(timeout=15)
    assert result == (
        {"created": 1, "linked": 2, "closed": 0}
        if kind == "ingestion"
        else {"created": 0, "linked": 0, "closed": 1}
    )


def test_operator_command_requires_explicit_context_and_sanitizes_errors(monkeypatch):
    population()
    for key, value in {
        "PATTERNS_COMPANY_REF": COMPANY,
        "PATTERNS_POLICY": POLICY,
        "PATTERNS_THRESHOLD": "2",
        "PATTERNS_WINDOW_DAYS": "1",
    }.items():
        monkeypatch.setenv(key, value)
    with pytest.raises(CommandError, match="details suppressed"):
        call_command("register_patterns", as_of=stamp(NOW))
    assert counts() == (0, 0, 0, 0, 0)
    output = io.StringIO()
    with patch("django.utils.timezone.now", return_value=NOW):
        call_command("register_patterns", as_of=stamp(NOW), verified_input=True, stdout=output)
    assert output.getvalue().strip() == "created=1 linked=2 closed=0"
    monkeypatch.delenv("PATTERNS_THRESHOLD")
    with pytest.raises(CommandError, match="^Registration failed; details suppressed.$"):
        call_command("register_patterns", as_of=stamp(NOW), verified_input=True)
