"""#257: críticos HTTP/PG sobre seguridad integrada; solo #389 usa snapshot privado."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier, Event
from unittest.mock import patch

import pytest
from django.db import close_old_connections, connection, transaction
from rest_framework.test import APIClient

from problems.models import Problem
from tests.factories import ProblemFactory

pytestmark = pytest.mark.django_db
URL = "/api/problems/v1/problemas/"


@pytest.fixture
def allowed(signed_client):
    """Escrituras con JWT firmado y permisos productivos, sin sustituir guardas."""
    return signed_client("administrador", permissions=["tickets:ver", "tickets:atender"])


@pytest.mark.parametrize("method,suffix", [("patch", ""), ("post", "estado/")])
def test_unagreed_mutation_is_closed(method, suffix):
    problem = ProblemFactory()
    before = Problem.objects.values().get()
    response = getattr(APIClient(), method)(f"{URL}{problem.pk}/{suffix}", {}, format="json")
    assert response.status_code == 401
    assert Problem.objects.values().get() == before


def test_signed_administrator_without_write_scope_is_denied(signed_client):
    client = signed_client("administrador", permissions=["tickets:ver"])
    problem = ProblemFactory()
    before = Problem.objects.values().get()
    assert client.post(f"{URL}{problem.pk}/estado/", {"estado": "en_analisis"}).status_code == 403
    assert client.patch(f"{URL}{problem.pk}/", {"causa_raiz": "Causa"}).status_code == 403
    assert Problem.objects.values().get() == before


@pytest.mark.django_db(transaction=True)
def test_patch_requires_outer_transaction_before_any_write():
    from problems.serializers import ProblemUpdateSerializer

    problem = ProblemFactory()
    serializer = ProblemUpdateSerializer(problem, data={"titulo": "Otro"}, partial=True)
    assert not serializer.is_valid()
    problem.refresh_from_db()
    assert problem.title != "Otro"


def test_patch_state_bypass_and_missing_cause_are_rejected(allowed):
    problem = ProblemFactory(status="en_analisis")
    before = Problem.objects.values().get()
    assert allowed.patch(f"{URL}{problem.pk}/", {"estado": "causa_identificada"}).status_code == 400
    assert (
        allowed.post(f"{URL}{problem.pk}/estado/", {"estado": "causa_identificada"}).status_code
        == 400
    )
    assert Problem.objects.values().get() == before


@pytest.mark.parametrize(
    "payload",
    [
        {"estado": "en_analisis", "asignado_a_id": "otro"},
        {"estado": "en_analisis", "resuelto_en": None},
        {"estado": "en_analisis", "otro": "x"},
        {"estado": 1},
        {"estado": "en_analisis", "causa_raiz": True},
        {"estado": "en_analisis", "causa_raiz": None},
    ],
)
def test_transition_rejects_extras_and_types_without_mutation(allowed, payload):
    problem = ProblemFactory()
    before = Problem.objects.values().get()
    response = allowed.post(f"{URL}{problem.pk}/estado/", payload, format="json")
    assert response.status_code == 400 and response.json()["codigo"] == "datos_invalidos"
    assert response.json()["campos"]
    assert Problem.objects.values().get() == before


def test_frontend_flow_dates_and_unrelated_fields(allowed):
    problem = ProblemFactory(assignee_id="ref", root_cause="Causa")
    for target in (
        "en_analisis",
        "causa_identificada",
        "error_conocido",
        "resuelto",
        "en_analisis",
        "causa_identificada",
        "resuelto",
        "cerrado",
    ):
        response = allowed.post(f"{URL}{problem.pk}/estado/", {"estado": target})
        assert response.status_code == 200
        problem.refresh_from_db()
        assert problem.root_cause == "Causa" and problem.assignee_id == "ref"
        if target == "resuelto":
            resolved = problem.resolved_at
            assert resolved is not None and resolved <= problem.updated_at
        if target == "en_analisis":
            assert problem.resolved_at is None
    assert problem.resolved_at == resolved
    before = Problem.objects.values().get()
    assert allowed.post(f"{URL}{problem.pk}/estado/", {"estado": "en_analisis"}).status_code == 409
    assert Problem.objects.values().get() == before


@pytest.mark.parametrize("state", ["causa_identificada", "error_conocido"])
def test_patch_cannot_erase_required_cause(allowed, state):
    problem = ProblemFactory(status=state)
    before = Problem.objects.values().get()
    assert allowed.patch(f"{URL}{problem.pk}/", {"causa_raiz": " "}).status_code == 400
    assert Problem.objects.values().get() == before


def test_patch_response_matches_updated_instance_and_database(allowed):
    problem = ProblemFactory(status="en_analisis", root_cause="Causa", assignee_id="ref")
    before = problem.updated_at
    response = allowed.patch(f"{URL}{problem.pk}/", {"titulo": "Nuevo"}, format="json")
    assert response.status_code == 200
    problem.refresh_from_db()
    body = response.json()
    assert body["titulo"] == problem.title == "Nuevo"
    assert body["causa_raiz"] == problem.root_cause == "Causa"
    assert body["asignado_a_id"] == problem.assignee_id == "ref"
    assert body["actualizado_en"] == problem.updated_at.isoformat().replace("+00:00", "Z")
    assert problem.updated_at > before


def test_rollback_after_save(allowed):
    problem = ProblemFactory(status="en_analisis")
    before = Problem.objects.values().get()
    original = Problem.save

    def failed(instance, *args, **kwargs):
        original(instance, *args, **kwargs)
        raise RuntimeError("synthetic failure")

    with patch.object(Problem, "save", failed), pytest.raises(RuntimeError):
        allowed.post(
            f"{URL}{problem.pk}/estado/", {"estado": "causa_identificada", "causa_raiz": "C"}
        )
    assert Problem.objects.values().get() == before


def in_connection(client, url, payload, signal, method="post"):
    close_old_connections()
    try:
        other = APIClient()
        other.credentials(**client._credentials)
        with connection.cursor() as cursor:
            cursor.execute("SET lock_timeout = '5s'")

        def before(execute, sql, params, many, context):
            if "FOR UPDATE" in sql:
                signal.wait(5) if isinstance(signal, Barrier) else signal.set()
            return execute(sql, params, many, context)

        with connection.execute_wrapper(before):
            return getattr(other, method)(url, payload, format="json").status_code
    finally:
        close_old_connections()


@pytest.mark.django_db(transaction=True)
def test_two_http_transitions_revalidate_locked_status(allowed):
    problem = ProblemFactory(status="error_conocido")
    with ThreadPoolExecutor(2) as pool:
        gate = Barrier(2)
        futures = [
            pool.submit(
                in_connection, allowed, f"{URL}{problem.pk}/estado/", {"estado": "resuelto"}, gate
            )
            for _ in range(2)
        ]
        assert sorted(f.result(15) for f in futures) == [200, 409]


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("transition_first", [True, False])
def test_patch_transition_race(allowed, transition_first):
    problem = ProblemFactory(status="en_analisis", root_cause="Causa")
    signal = Event()
    detail = f"{URL}{problem.pk}/"
    with ThreadPoolExecutor(1) as pool:
        with transaction.atomic():
            Problem.objects.select_for_update().get(pk=problem.pk)
            url, body, method = (
                (detail, {"causa_raiz": ""}, "patch")
                if transition_first
                else (detail + "estado/", {"estado": "causa_identificada"}, "post")
            )
            future = pool.submit(in_connection, allowed, url, body, signal, method)
            assert signal.wait(5) and not future.done()
            response = (
                allowed.post(detail + "estado/", {"estado": "causa_identificada"})
                if transition_first
                else allowed.patch(detail, {"causa_raiz": ""})
            )
            assert response.status_code == 200
        assert future.result(15) == 400


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("http_first", [True, False])
def test_close_registration_race_preserves_observed_boundary(allowed, http_first):
    pytest.importorskip("recurrence.registration", reason="Requiere snapshot PR389")
    from recurrence.detection import POLICY
    from recurrence.models import ProblemEpisode
    from recurrence.registration import register
    from tests.test_registration import COMPANY, NOW, counts, execute, population

    population()
    execute()
    problem = Problem.objects.get()
    signal = Event()
    observed = NOW + timedelta(hours=1)

    with patch("django.utils.timezone.now", return_value=observed):

        def run_registration():
            return register(
                company_ref=COMPANY, threshold=2, window_days=1, as_of=NOW, policy=POLICY
            )

        def registration():
            close_old_connections()
            try:
                with connection.execute_wrapper(
                    lambda run, sql, p, m, c: (
                        (signal.set() if "FOR UPDATE" in sql else None) or run(sql, p, m, c)
                    )
                ):
                    return run_registration()
            finally:
                close_old_connections()

        with ThreadPoolExecutor(1) as pool:
            with transaction.atomic():
                Problem.objects.select_for_update().get(pk=problem.pk)
                future = (
                    pool.submit(registration)
                    if http_first
                    else pool.submit(
                        in_connection,
                        allowed,
                        f"{URL}{problem.pk}/estado/",
                        {"estado": "cerrado"},
                        signal,
                    )
                )
                assert signal.wait(5) and not future.done()
                if http_first:
                    assert (
                        allowed.post(
                            f"{URL}{problem.pk}/estado/", {"estado": "cerrado"}
                        ).status_code
                        == 200
                    )
                else:
                    assert run_registration()["closed"] == 0
            future.result(15)
        run_registration()
        assert ProblemEpisode.objects.get().closed_at == observed
        before = counts()
        assert run_registration()["created"] == 0 and counts() == before
        assert (
            allowed.post(f"{URL}{problem.pk}/estado/", {"estado": "en_analisis"}).status_code == 409
        )
