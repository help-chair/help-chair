"""PATCH de contenido serializado con escritores reales de PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch

import pytest
from django.db import close_old_connections, connection, transaction
from rest_framework.test import APIClient

from problems.models import Problem
from problems.serializers import ProblemUpdateSerializer
from tests import test_transition_guards as signed_tests
from tests.factories import ProblemFactory

pytestmark = pytest.mark.django_db
# JWT RS256 firmado con clave efímera y JWKS simulado, más el permiso de ensayo de PATCH.
signed = signed_tests.signed
allowed = signed_tests.allowed


@pytest.mark.django_db(transaction=True)
def test_patch_waits_for_row_lock_and_preserves_other_committed_fields(allowed):
    assert connection.vendor == "postgresql"
    problem = ProblemFactory(priority="baja")
    started = Event()

    def edit():
        close_old_connections()
        try:
            # Cada hilo usa su propio cliente con el mismo Bearer RS256 firmado (fixtures de #394):
            # la petición pasa por la validación real del JWT antes de pedir el bloqueo.
            other = APIClient()
            other.credentials(**allowed._credentials)
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '5s'")

            def before_query(execute, sql, params, many, context):
                if "FOR UPDATE" in sql:
                    started.set()
                return execute(sql, params, many, context)

            with connection.execute_wrapper(before_query):
                response = other.patch(
                    f"/api/problems/v1/problemas/{problem.pk}/", {"titulo": "Nuevo"}, format="json"
                )
            return response.status_code, response.json()
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            locked = Problem.objects.select_for_update().get(pk=problem.pk)
            future = pool.submit(edit)
            assert started.wait(5) and not future.done()
            locked.priority = "critica"
            locked.status = "en_analisis"
            locked.save(update_fields=["priority", "status"])
        code, body = future.result(timeout=15)
    assert code == 200
    assert (body["titulo"], body["prioridad"], body["estado"]) == (
        "Nuevo",
        "critica",
        "en_analisis",
    )
    problem.refresh_from_db()
    assert (problem.title, problem.priority, problem.status) == ("Nuevo", "critica", "en_analisis")


def test_stale_serializer_does_not_save_unsubmitted_state_or_priority():
    problem = ProblemFactory()
    serializer = ProblemUpdateSerializer(problem, data={"titulo": "Nuevo"}, partial=True)
    assert serializer.is_valid()
    Problem.objects.filter(pk=problem.pk).update(status="en_analisis", priority="alta")
    serializer.save()
    problem.refresh_from_db()
    assert (problem.title, problem.status, problem.priority) == ("Nuevo", "en_analisis", "alta")


def test_failure_after_update_rolls_back_whole_http_patch(api):
    problem = ProblemFactory()
    before = Problem.objects.values().get(pk=problem.pk)
    original = Problem.save

    def save_then_fail(instance, *args, **kwargs):
        original(instance, *args, **kwargs)
        raise RuntimeError("synthetic failure")

    with patch.object(Problem, "save", save_then_fail), pytest.raises(RuntimeError):
        api.patch(f"/api/problems/v1/problemas/{problem.pk}/", {"titulo": "Nuevo"}, format="json")
    assert Problem.objects.values().get(pk=problem.pk) == before
