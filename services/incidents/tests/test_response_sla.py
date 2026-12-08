"""SLA de atención (primera respuesta) por prioridad (#507)."""

from datetime import timedelta

import pytest
from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient

from incidents.management.commands.check_sla import SLA_ACTOR, check_sla
from incidents.messaging.incoming import process_event_message
from incidents.models import Incident, IncidentHistory, Status
from incidents.sla import DEFAULT_RESPONSE_MINUTES, ResponseState, parse_response_minutes
from tests.test_messaging import valid_routed_event

pytestmark = pytest.mark.django_db
URL = "/api/incidents/v1/incidents/"


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture(autouse=True)
def alertas(settings):
    settings.INCIDENT_ALERT_EMAILS = ["mesa@empresa.com"]


def crear(api, impact="medio", urgency="media"):
    response = api.post(
        URL,
        {"title": "VPN caída", "impact": impact, "urgency": urgency, "reported_by": "usr-ana"},
        format="json",
    )
    assert response.status_code == 201, response.json()
    return response.json()


def vencer(pk):
    Incident.objects.filter(pk=pk).update(response_due_at=timezone.now() - timedelta(minutes=1))


@pytest.mark.parametrize(
    ("impact", "urgency", "priority"),
    [
        ("alto", "alta", "P1"),
        ("medio", "alta", "P2"),
        ("medio", "media", "P3"),
        ("bajo", "baja", "P4"),
    ],
)
def test_al_crear_calcula_la_fecha_de_atencion(api, impact, urgency, priority):
    body = crear(api, impact, urgency)
    incident = Incident.objects.get(pk=body["id"])
    assert incident.priority == priority
    expected = timedelta(minutes=DEFAULT_RESPONSE_MINUTES[priority])
    assert incident.response_due_at - incident.created_at == expected
    assert body["response_status"] == ResponseState.PENDING
    assert body["responded_at"] is None


def test_asignar_cumple_la_atencion(api):
    body = crear(api)
    response = api.patch(
        f"{URL}{body['id']}/",
        {"status": Status.ASSIGNED, "assigned_to": "usr-marta"},
        format="json",
    )
    assert response.json()["responded_at"] is not None
    assert response.json()["response_status"] == ResponseState.MET


def test_atender_tarde_queda_incumplida(api):
    body = crear(api)
    vencer(body["id"])
    assert api.get(f"{URL}{body['id']}/").json()["response_status"] == ResponseState.OVERDUE
    response = api.patch(f"{URL}{body['id']}/", {"assigned_to": "usr-marta"}, format="json")
    assert response.json()["response_status"] == ResponseState.MISSED


def test_cambiar_prioridad_antes_de_atender_recalcula(api):
    body = crear(api, "bajo", "baja")  # P4 = 8 h
    response = api.patch(
        f"{URL}{body['id']}/", {"impact": "alto", "urgency": "alta"}, format="json"
    )
    incident = Incident.objects.get(pk=body["id"])
    assert response.json()["priority"] == "P1"
    assert incident.response_due_at - incident.created_at == timedelta(minutes=15)


def test_cambiar_prioridad_despues_de_atender_no_mueve_la_fecha(api):
    body = crear(api, "bajo", "baja")
    api.patch(f"{URL}{body['id']}/", {"assigned_to": "usr-marta"}, format="json")
    before = Incident.objects.get(pk=body["id"]).response_due_at
    api.patch(f"{URL}{body['id']}/", {"impact": "alto", "urgency": "alta"}, format="json")
    assert Incident.objects.get(pk=body["id"]).response_due_at == before


def test_monitor_avisa_una_sola_vez_la_atencion_vencida(api, django_capture_on_commit_callbacks):
    body = crear(api)
    vencer(body["id"])
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        result = check_sla()
    assert result["response_overdue"] == 1
    incident = Incident.objects.get(pk=body["id"])
    assert incident.response_breached_at is not None
    assert IncidentHistory.objects.filter(
        incident=incident, field_name="response_breached_at", changed_by=SLA_ACTOR
    ).exists()
    assert [m.subject for m in mail.outbox] == [f"[{incident.code}] Atención vencida"]
    assert check_sla()["response_overdue"] == 0


def test_monitor_ignora_los_ya_atendidos_y_los_cerrados(api):
    atendido = crear(api)
    api.patch(f"{URL}{atendido['id']}/", {"assigned_to": "usr-marta"}, format="json")
    cancelado = crear(api)
    api.patch(
        f"{URL}{cancelado['id']}/",
        {"status": Status.CANCELLED, "status_reason": "duplicado"},
        format="json",
    )
    vencer(atendido["id"])
    vencer(cancelado["id"])
    assert check_sla()["response_overdue"] == 0


def test_eventos_puede_traer_la_fecha_de_atencion():
    incident, _ = process_event_message(
        valid_routed_event(
            resolution_due_at="2026-11-20T14:00:00Z", response_due_at="2026-11-20T10:15:00Z"
        )
    )
    assert incident.response_due_at.isoformat() == "2026-11-20T10:15:00+00:00"
    assert incident.sla_source == "events"


def test_tabla_configurable(settings, api):
    settings.INCIDENT_SLA_RESPONSE_MINUTES = "P3=30"
    body = crear(api)
    incident = Incident.objects.get(pk=body["id"])
    assert incident.response_due_at - incident.created_at == timedelta(minutes=30)
    assert parse_response_minutes("P1=5,P9=1,P2=x") == {**DEFAULT_RESPONSE_MINUTES, "P1": 5}
