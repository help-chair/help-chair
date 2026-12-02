"""Complemento de #292: tipos contractuales, referencia literal y PATCH seguro."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch

import pytest
from django.db import close_old_connections, connection, transaction
from rest_framework.test import APIClient

from problems.models import KnownError
from problems.serializers import KnownErrorUpdateSerializer
from tests import test_transition_guards as signed_tests
from tests.factories import KnownErrorFactory, ProblemFactory

pytestmark = pytest.mark.django_db
URL = "/api/problems/v1/errores-conocidos/"
# JWT RS256 firmado con clave efímera y JWKS simulado (fixture de #394).
signed = signed_tests.signed


@pytest.fixture
def editor(signed, monkeypatch):
    """Como ``allowed`` de #394, pero con el permiso de ensayo de editar errores conocidos."""
    client, policy = signed
    from problems.views import KnownErrorViewSet

    # Solo fixtures: conserva has_permission real y no aprueba ninguna política de producción.
    class TestPolicy(policy.OperationPermission):
        def has_object_permission(self, request, view, obj):
            return self.has_permission(request, view)

    monkeypatch.setattr(KnownErrorViewSet, "permission_classes", [TestPolicy])
    monkeypatch.setitem(
        policy.OPERATION_PERMISSIONS, "known_errors.partial_update", frozenset({"tickets:ver"})
    )
    return client()


def payload(problem):
    return {
        "problema_id": problem.pk,
        "titulo": "Título",
        "descripcion": "Descripción",
        "causa_raiz": "Causa",
        "workaround": "Alternativa",
    }


@pytest.mark.parametrize(
    "field", ["titulo", "descripcion", "causa_raiz", "workaround", "articulo_kb_id"]
)
@pytest.mark.parametrize("value", [1, True, None, [], {}])
@pytest.mark.parametrize("method", ["post", "patch"])
def test_known_text_fields_reject_non_strings_without_mutation(api, field, value, method):
    entry = KnownErrorFactory()
    before = KnownError.objects.values().get(pk=entry.pk)
    data = payload(entry.problem) if method == "post" else {}
    data[field] = value
    response = getattr(api, method)(
        URL if method == "post" else f"{URL}{entry.pk}/", data, format="json"
    )
    assert response.status_code == 400 and field in response.json()["campos"]
    assert KnownError.objects.values().get(pk=entry.pk) == before
    assert KnownError.objects.count() == 1


@pytest.mark.parametrize("value", [1, 0, "true", "false", None, [], {}])
@pytest.mark.parametrize("method", ["post", "patch"])
def test_known_boolean_field_rejects_other_json_types(api, value, method):
    entry = KnownErrorFactory()
    data = payload(entry.problem) if method == "post" else {}
    data["activo"] = value
    response = getattr(api, method)(
        URL if method == "post" else f"{URL}{entry.pk}/", data, format="json"
    )
    assert response.status_code == 400 and "activo" in response.json()["campos"]
    entry.refresh_from_db()
    assert entry.is_active and KnownError.objects.count() == 1


@pytest.mark.parametrize("reference", ["", " KB/Á-1 ", " " * 64])
def test_literal_external_reference_and_real_booleans_round_trip(api, reference):
    body = payload(ProblemFactory()) | {
        "articulo_kb_id": reference,
        "activo": False,
        "extra": "ignored",
    }
    response = api.post(URL, body, format="json")
    assert response.status_code == 201
    assert response.json()["articulo_kb_id"] == reference and response.json()["activo"] is False
    entry = KnownError.objects.get()
    other = ProblemFactory()
    response = api.patch(
        f"{URL}{entry.pk}/",
        {"activo": True, "problema_id": other.pk, "extra": "ignored"},
        format="json",
    )
    assert response.status_code == 200 and response.json()["problema_id"] == entry.problem_id
    assert "extra" not in response.json()
    entry.refresh_from_db()
    assert entry.is_active and entry.kb_article_id == reference


def test_stale_serializer_saves_only_submitted_fields():
    entry = KnownErrorFactory()
    serializer = KnownErrorUpdateSerializer(entry, data={"titulo": "Editado"}, partial=True)
    assert serializer.is_valid()
    KnownError.objects.filter(pk=entry.pk).update(workaround="Concurrente", is_active=False)
    serializer.save()
    entry.refresh_from_db()
    assert (entry.title, entry.workaround, entry.is_active) == ("Editado", "Concurrente", False)


@pytest.mark.django_db(transaction=True)
def test_patch_waits_for_row_lock_and_keeps_other_committed_fields(editor):
    assert connection.vendor == "postgresql"
    entry, attempted = KnownErrorFactory(), Event()

    def edit():
        close_old_connections()
        try:
            # Cada hilo usa su propio cliente con el mismo Bearer RS256 firmado (fixtures de #394):
            # la petición pasa por la validación real del JWT antes de pedir el bloqueo.
            other = APIClient()
            other.credentials(**editor._credentials)
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '5s'")

            def execute(run, sql, params, many, context):
                if "FOR UPDATE" in sql:
                    attempted.set()
                return run(sql, params, many, context)

            with connection.execute_wrapper(execute):
                return other.patch(
                    f"{URL}{entry.pk}/", {"titulo": "Editado"}, format="json"
                ).status_code
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            locked = KnownError.objects.select_for_update().get(pk=entry.pk)
            pending = pool.submit(edit)
            assert attempted.wait(5) and not pending.done()
            locked.workaround = "Concurrente"
            locked.save(update_fields=["workaround"])
        assert pending.result(timeout=15) == 200
    entry.refresh_from_db()
    assert (entry.title, entry.workaround) == ("Editado", "Concurrente")


def test_storage_failure_rolls_back_whole_patch(api):
    entry = KnownErrorFactory()
    before, original = KnownError.objects.values().get(pk=entry.pk), KnownError.save

    def fail(instance, *args, **kwargs):
        original(instance, *args, **kwargs)
        raise RuntimeError("synthetic failure")

    with patch.object(KnownError, "save", fail), pytest.raises(RuntimeError):
        api.patch(f"{URL}{entry.pk}/", {"titulo": "No guardar"}, format="json")
    assert KnownError.objects.values().get(pk=entry.pk) == before
