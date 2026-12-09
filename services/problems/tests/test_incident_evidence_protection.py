"""Evidencia real de episodios, sin simular ProtectedError ni crear otra API."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Event

import pytest
from django.db import close_old_connections, connection, transaction

from problems.models import Problem, ProblemIncident
from recurrence.models import (
    EpisodeIncident,
    IncidentObservation,
    ProblemEpisode,
    RegisteredPattern,
)
from tests.factories import ProblemFactory, ProblemIncidentFactory

pytestmark = pytest.mark.django_db
NOW = datetime(2026, 11, 25, tzinfo=UTC)


def evidence():
    problem = ProblemFactory()
    link = ProblemIncidentFactory(problem=problem, incident_id="1")
    pattern = RegisteredPattern.objects.create(
        company_ref="empresa-sintetica",
        policy="politica-sintetica",
        affected_service="servicio",
        evaluated_through=NOW,
        observed_through=NOW,
    )
    episode = ProblemEpisode.objects.create(
        pattern=pattern,
        number=1,
        problem=problem,
        opened_at=NOW,
        opening_threshold=2,
        opening_window_days=1,
    )
    observation = IncidentObservation.objects.create(
        company_ref=pattern.company_ref,
        incident_ref="1",
        affected_service="servicio",
        occurred_at=NOW,
        received_at=NOW,
        payload_digest="a" * 64,
    )
    EpisodeIncident.objects.create(episode=episode, observation=observation, link=link)
    return link


def url(link):
    return f"/api/problems/v1/problemas/{link.problem_id}/incidentes/{link.incident_id}/"


def snapshot():
    return [
        list(model.objects.order_by("pk").values())
        for model in [
            Problem,
            ProblemIncident,
            RegisteredPattern,
            ProblemEpisode,
            IncidentObservation,
            EpisodeIncident,
        ]
    ]


def test_protected_link_returns_domain_409_without_changing_history(api):
    link = evidence()
    before = snapshot()
    response = api.delete(url(link))
    assert response.status_code == 409
    assert response.json() == {
        "codigo": "vinculo_protegido",
        "detalle": "El vínculo conserva evidencia de un episodio y no puede eliminarse.",
    }
    assert snapshot() == before


def test_unprotected_link_still_deletes_with_204(api):
    link = ProblemIncidentFactory()
    assert api.delete(url(link)).status_code == 204
    assert not ProblemIncident.objects.filter(pk=link.pk).exists()
    assert Problem.objects.filter(pk=link.problem_id).exists()


def test_missing_link_and_missing_parent_keep_404(api):
    link = ProblemIncidentFactory()
    assert api.delete(url(link).replace(link.incident_id + "/", "missing/")).status_code == 404
    assert api.delete(url(link).replace(str(link.problem_id) + "/", "999999/")).status_code == 404
    assert ProblemIncident.objects.filter(pk=link.pk).exists()


@pytest.mark.django_db(transaction=True)
def test_protected_delete_waits_for_real_parent_row_lock(api):
    assert connection.vendor == "postgresql"
    link, attempted = evidence(), Event()
    before = snapshot()

    def delete():
        close_old_connections()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '5s'")

            def execute(run, sql, params, many, context):
                if "FOR UPDATE" in sql:
                    attempted.set()
                return run(sql, params, many, context)

            with connection.execute_wrapper(execute):
                # Política sintética de negocio de #392; no omitirla usando
                # un cliente anónimo, que producción ahora rechaza antes del SQL.
                return api.delete(url(link)).status_code
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            Problem.objects.select_for_update().get(pk=link.problem_id)
            pending = pool.submit(delete)
            assert attempted.wait(5) and not pending.done()
        assert pending.result(timeout=15) == 409
    assert snapshot() == before
