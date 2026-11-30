"""Recorridos #267: HTTP en proceso, JWT firmado y PostgreSQL; no Incidencias remoto."""

from datetime import timedelta
from urllib.parse import quote
from uuid import uuid4

import pytest
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIClient

from problems.models import KnownError, Problem, ProblemIncident
from recurrence.detection import POLICY, detect
from recurrence.models import EpisodeIncident, IncidentObservation, ProblemEpisode
from recurrence.observations import ingest
from recurrence.registration import register
from tests import test_authentication_integration as auth_tests

pytestmark = pytest.mark.django_db
token = auth_tests.token
BASE = "/api/problems/v1/"


@pytest.fixture
def operator(token, monkeypatch):
    from core import permissions
    from problems.views import KnownErrorViewSet, ProblemViewSet

    # Política SINTÉTICA local a esta prueba, nunca matriz de producción aprobada.
    class JourneyPolicy(permissions.OperationPermission):
        def has_object_permission(self, request, view, obj):
            return self.has_permission(request, view)

    for operation in permissions.OPERATION_PERMISSIONS:
        monkeypatch.setitem(
            permissions.OPERATION_PERMISSIONS, operation, frozenset({"tickets:atender"})
        )
    for view in (ProblemViewSet, KnownErrorViewSet):
        monkeypatch.setattr(view, "permission_classes", [JourneyPolicy])
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Bearer " + token(permisos=["tickets:atender"]))
    return client


@pytest.mark.parametrize("resource", ["problemas/", "errores-conocidos/"])
def test_unagreed_journey_is_closed(token, resource):
    client = APIClient()
    assert client.post(BASE + resource, {}, format="json").status_code == 401
    client.credentials(HTTP_AUTHORIZATION="Bearer " + token(rol="administrador"))
    assert client.post(BASE + resource, {}, format="json").status_code == 403
    assert client.get(BASE + resource).status_code == 403
    assert not Problem.objects.exists() and not KnownError.objects.exists()


def test_manual_problem_known_error_and_literal_links(operator):
    assert connection.vendor == "postgresql"
    created = operator.post(
        BASE + "problemas/",
        {"titulo": "Fallo de impresión", "descripcion": "Investigación sintética"},
        format="json",
    )
    assert created.status_code == 201
    pk = created.json()["id"]
    detail = f"{BASE}problemas/{pk}/"
    assert operator.get(detail).json() == created.json()
    edited = operator.patch(detail, {"titulo": "Impresión intermitente"}, format="json")
    assert edited.status_code == 200
    assert Problem.objects.get(pk=pk).title == edited.json()["titulo"]
    assert operator.get(BASE + "problemas/").json()["results"][0]["id"] == pk

    reference = "  INC-á+007  "  # Identidad literal, no UUID ni normalización.
    links = detail + "incidentes/"
    payload = {"incidente_id": reference}
    assert operator.post(links, payload, format="json").status_code == 201
    assert operator.post(links, payload, format="json").status_code == 409
    assert operator.get(links).json()[0]["incidente_id"] == reference
    assert ProblemIncident.objects.get(problem_id=pk).incident_id == reference
    unlink = links + quote(reference, safe="") + "/"
    assert operator.delete(unlink).status_code == 204
    assert operator.delete(unlink).status_code == 404
    assert operator.get(links).json() == []

    state = detail + "estado/"
    assert operator.post(state, {"estado": "en_analisis"}).status_code == 200
    assert operator.post(state, {"estado": "causa_identificada"}).status_code == 400
    assert Problem.objects.get(pk=pk).status == "en_analisis"
    assert operator.patch(detail, {"causa_raiz": "Controlador incompatible"}).status_code == 200
    for target in ("causa_identificada", "error_conocido"):
        assert operator.post(state, {"estado": target}).status_code == 200
    errors = BASE + "errores-conocidos/"
    created_error = operator.post(
        errors,
        {
            "problema_id": pk,
            "titulo": "Controlador",
            "descripcion": "Diagnóstico sintético",
            "causa_raiz": "Controlador incompatible",
            "workaround": "Reiniciar cola",
        },
        format="json",
    )
    assert created_error.status_code == 201
    error_detail = f"{errors}{created_error.json()['id']}/"
    assert operator.get(error_detail).json() == created_error.json()
    assert (
        operator.patch(error_detail, {"workaround": "Usar controlador alterno"}).status_code == 200
    )
    assert operator.get(errors).json()["count"] == 1
    assert KnownError.objects.get().workaround == "Usar controlador alterno"
    for target in ("resuelto", "cerrado"):
        assert operator.post(state, {"estado": target}).status_code == 200
    final = operator.get(detail).json()
    assert final["estado"] == "cerrado" and final["resuelto_en"] is not None
    assert operator.post(state, {"estado": "en_analisis"}).status_code == 409
    assert operator.get(detail).json() == final


def test_controlled_observation_to_episode_and_http_closure(operator, settings):
    assert connection.vendor == "postgresql"
    company = settings.ACCESS_IDENTITY["company"]
    occurred = timezone.now() - timedelta(hours=1)
    stamp = occurred.isoformat().replace("+00:00", "Z")
    messages = [
        {
            "id": str(uuid4()),
            "type": "incident.observed",
            "version": 1,
            "origin": "incidents",
            "timestamp": stamp,
            "occurred_at": stamp,
            "payload": {
                "company_ref": company,
                "incident_ref": ref,
                "created_at": stamp,
                "affected_service": "impresion",
            },
        }
        for ref in ("701", "702")
    ]
    for message in messages:
        arguments = dict(company_ref=company, producer="incidents", received_at=timezone.now())
        assert ingest(message, **arguments) == "accepted"
        assert ingest(message, **arguments) == "duplicate-message"
    options = dict(
        company_ref=company, threshold=2, window_days=1, as_of=timezone.now(), policy=POLICY
    )
    assert detect(**options)["candidates"][0]["count"] == 2
    assert register(**options) == {"created": 1, "linked": 2, "closed": 0}
    assert register(**options) == {"created": 0, "linked": 0, "closed": 0}
    episode = ProblemEpisode.objects.get()
    detail = f"{BASE}problemas/{episode.problem_id}/"
    assert operator.get(detail).json()["origen"] == "patron"
    assert {row["incidente_id"] for row in operator.get(detail + "incidentes/").json()} == {
        "701",
        "702",
    }
    assert operator.delete(detail + "incidentes/701/").status_code == 409
    assert operator.post(detail + "estado/", {"estado": "cerrado"}).status_code == 200
    options["as_of"] = timezone.now()
    assert register(**options) == {"created": 0, "linked": 0, "closed": 1}
    assert register(**options) == {"created": 0, "linked": 0, "closed": 0}
    episode.refresh_from_db()
    assert episode.closed_at is not None
    assert Problem.objects.count() == ProblemEpisode.objects.count() == 1
    assert IncidentObservation.objects.count() == EpisodeIncident.objects.count() == 2
    assert operator.get(detail).json()["estado"] == "cerrado"
    assert len(operator.get(detail + "incidentes/").json()) == 2
