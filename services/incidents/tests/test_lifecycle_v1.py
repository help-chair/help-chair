"""Ciclo de vida v1: SLA, motivos, escalamiento, encuesta y notificaciones."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient

from incidents.models import Escalation, Incident, IncidentHistory, SatisfactionSurvey, Status
from incidents.sla import DEFAULT_SLA_HOURS, SlaState, parse_sla_hours, sla_state

pytestmark = pytest.mark.django_db
URL = "/api/incidents/v1/incidents/"
ESCALATIONS = "/api/incidents/v1/escalations/"


@pytest.fixture
def api():
    return APIClient()


def crear(api, **extra):
    data = {
        "title": "No abre nómina",
        "impact": "medio",
        "urgency": "alta",
        "reported_by": "usr-ana",
        **extra,
    }
    response = api.post(URL, data, format="json")
    assert response.status_code == 201, response.json()
    return response.json()


def editar(api, pk, **data):
    return api.patch(f"{URL}{pk}/", data, format="json")


def llevar_a(api, pk, *estados):
    for estado in estados:
        data = {"status": estado}
        if estado == Status.ASSIGNED:
            data["assigned_to"] = "usr-marta"
        if estado in (Status.REOPENED, Status.CANCELLED, Status.REJECTED):
            data["status_reason"] = "motivo de prueba"
        response = editar(api, pk, **data)
        assert response.status_code == 200, response.json()
    return response.json()


# --- SLA ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("impact", "urgency", "hours"),
    [("alto", "alta", 4), ("alto", "media", 8), ("medio", "media", 24), ("bajo", "baja", 72)],
)
def test_sla_por_prioridad_al_crear(api, impact, urgency, hours):
    data = crear(api, impact=impact, urgency=urgency)
    incident = Incident.objects.get(pk=data["id"])
    assert incident.sla_due_at - incident.created_at == timedelta(hours=hours)
    assert data["sla_status"] == SlaState.ON_TIME
    assert data["sla_source"] == "local"


def test_sla_configurable_por_entorno(api, settings):
    settings.INCIDENT_SLA_HOURS = "P2=2"
    incident = Incident.objects.get(pk=crear(api)["id"])  # medio × alta = P2
    assert incident.sla_due_at - incident.created_at == timedelta(hours=2)


def test_parse_sla_hours_ignora_valores_invalidos():
    assert parse_sla_hours("P1=1,P2=x,P9=3,P3=-1,basura") == {**DEFAULT_SLA_HOURS, "P1": 1.0}
    assert parse_sla_hours({"p4": 10}) == {**DEFAULT_SLA_HOURS, "P4": 10.0}
    assert parse_sla_hours(None) == DEFAULT_SLA_HOURS


def test_cambiar_prioridad_recalcula_el_sla(api):
    data = crear(api)  # P2 = 8 h
    response = editar(api, data["id"], impact="alto")  # alto × alta = P1 = 4 h
    assert response.status_code == 200
    incident = Incident.objects.get(pk=data["id"])
    assert incident.priority == "P1"
    assert incident.sla_due_at - incident.created_at == timedelta(hours=4)


def test_en_espera_pausa_y_reanudar_recorre_el_sla(api):
    data = crear(api)
    llevar_a(api, data["id"], Status.ASSIGNED, Status.ON_HOLD)
    incident = Incident.objects.get(pk=data["id"])
    due_before = incident.sla_due_at
    assert incident.sla_paused_at is not None
    assert incident.sla_status == SlaState.PAUSED

    # Simula dos horas de pausa.
    Incident.objects.filter(pk=incident.pk).update(
        sla_paused_at=incident.sla_paused_at - timedelta(hours=2)
    )
    llevar_a(api, data["id"], Status.IN_PROGRESS)
    incident.refresh_from_db()
    assert incident.sla_paused_at is None
    assert incident.sla_paused_seconds >= 7200
    assert incident.sla_due_at - due_before >= timedelta(hours=2)


def test_sla_estado_cumplido_e_incumplido(api):
    data = crear(api)
    llevar_a(api, data["id"], Status.ASSIGNED, Status.IN_PROGRESS, Status.RESOLVED)
    incident = Incident.objects.get(pk=data["id"])
    assert incident.sla_status == SlaState.MET
    incident.resolved_at = incident.sla_due_at + timedelta(minutes=1)
    assert sla_state(incident) == SlaState.MISSED


def test_sla_estados_por_vencer_vencido_y_sin_sla(api):
    incident = Incident.objects.get(pk=crear(api)["id"])
    now = timezone.now()
    incident.sla_due_at = now + timedelta(minutes=30)  # < 25 % de 8 h
    assert sla_state(incident, now) == SlaState.AT_RISK
    incident.sla_due_at = now - timedelta(minutes=1)
    assert sla_state(incident, now) == SlaState.BREACHED
    incident.status = Status.CANCELLED
    assert sla_state(incident, now) == SlaState.NONE
    incident.sla_due_at = None
    assert sla_state(incident, now) == SlaState.NONE


def test_filtro_sla_vencido(api):
    vencido = crear(api)
    crear(api, title="Otro")
    Incident.objects.filter(pk=vencido["id"]).update(
        sla_due_at=timezone.now() - timedelta(minutes=5)
    )
    response = api.get(URL, {"sla_status": "vencido"})
    assert [item["id"] for item in response.json()["results"]] == [vencido["id"]]


# --- Motivos -----------------------------------------------------------------------------------


@pytest.mark.parametrize("estado", [Status.CANCELLED, Status.REJECTED])
def test_cancelar_o_rechazar_exige_motivo(api, estado):
    data = crear(api)
    response = editar(api, data["id"], status=estado)
    assert response.status_code == 400
    assert "status_reason" in response.json()["campos"]

    response = editar(api, data["id"], status=estado, status_reason="Era una petición")
    assert response.status_code == 200
    assert response.json()["status_reason"] == "Era una petición"


def test_reabrir_exige_motivo_y_queda_en_historial(api):
    data = crear(api)
    llevar_a(api, data["id"], Status.ASSIGNED, Status.IN_PROGRESS, Status.RESOLVED)
    assert editar(api, data["id"], status=Status.REOPENED).status_code == 400
    response = editar(
        api, data["id"], status=Status.REOPENED, status_reason="Volvió a fallar", changed_by="u1"
    )
    assert response.status_code == 200
    assert response.json()["resolved_at"] is None
    assert IncidentHistory.objects.filter(
        incident_id=data["id"], field_name="status_reason", new_value="Volvió a fallar"
    ).exists()


def test_notas_de_resolucion(api):
    data = crear(api)
    llevar_a(api, data["id"], Status.ASSIGNED, Status.IN_PROGRESS)
    response = editar(
        api, data["id"], status=Status.RESOLVED, resolution_notes="Se reinició el servicio"
    )
    assert response.status_code == 200
    assert response.json()["resolution_notes"] == "Se reinició el servicio"


# --- Escalamiento --------------------------------------------------------------------------------


def test_escalar_sube_nivel_y_mueve_grupo(api):
    data = crear(api)
    response = api.post(
        f"{URL}{data['id']}/escalate/",
        {"reason": "N1 no tiene acceso", "escalated_by": "usr-luis"},
        format="json",
    )
    assert response.status_code == 201
    body = response.json()
    assert body["level"] == 2
    assert body["escalated_by"] == "usr-luis"
    assert body["automatic"] is False
    assert body["incident_code"] == data["code"]
    incident = Incident.objects.get(pk=data["id"])
    assert incident.support_level == 2
    assert incident.assignment_group == "nivel-2"
    assert IncidentHistory.objects.filter(
        incident=incident, field_name="support_level", changed_by="usr-luis"
    ).exists()


def test_escalar_respeta_grupo_propio(api):
    data = crear(api, assignment_group="redes")
    api.post(f"{URL}{data['id']}/escalate/", {"reason": "x"}, format="json")
    incident = Incident.objects.get(pk=data["id"])
    assert (incident.support_level, incident.assignment_group) == (2, "redes")


def test_escalar_exige_motivo_y_tope_nivel_3(api):
    data = crear(api)
    assert api.post(f"{URL}{data['id']}/escalate/", {}, format="json").status_code == 400
    for _ in range(2):
        assert (
            api.post(f"{URL}{data['id']}/escalate/", {"reason": "x"}, format="json").status_code
            == 201
        )
    response = api.post(f"{URL}{data['id']}/escalate/", {"reason": "x"}, format="json")
    assert response.status_code == 400
    assert "nivel 3" in response.json()["detalle"]


def test_incidente_resuelto_no_se_escala(api):
    data = crear(api)
    llevar_a(api, data["id"], Status.ASSIGNED, Status.IN_PROGRESS, Status.RESOLVED)
    response = api.post(f"{URL}{data['id']}/escalate/", {"reason": "x"}, format="json")
    assert response.status_code == 400
    assert editar(api, data["id"], assignment_group="nivel-2").status_code == 400


def test_escalar_desde_el_frontend_con_grupo_deja_registro(api):
    data = crear(api, assignment_group="nivel-1")
    response = editar(api, data["id"], assignment_group="nivel-3", changed_by="usr-sup")
    assert response.status_code == 200
    assert response.json()["support_level"] == 3
    niveles = list(Escalation.objects.order_by("level").values_list("level", "escalated_by"))
    assert niveles == [(2, "usr-sup"), (3, "usr-sup")]


def test_no_se_baja_de_nivel(api):
    data = crear(api, assignment_group="nivel-2")
    response = editar(api, data["id"], assignment_group="nivel-1")
    assert response.status_code == 400


def test_listar_y_marcar_escalamientos(api):
    data = crear(api)
    otro = crear(api, title="Otro")
    escalation_id = api.post(f"{URL}{data['id']}/escalate/", {"reason": "x"}, format="json").json()[
        "id"
    ]
    api.post(f"{URL}{otro['id']}/escalate/", {"reason": "y"}, format="json")

    assert len(api.get(ESCALATIONS).json()["results"]) == 2
    filtrados = api.get(ESCALATIONS, {"incident": data["id"]}).json()["results"]
    assert [item["id"] for item in filtrados] == [escalation_id]
    assert api.get(ESCALATIONS, {"incident": "abc"}).status_code == 400

    response = api.post(f"{ESCALATIONS}{escalation_id}/mark-called/")
    assert response.status_code == 200
    assert response.json()["called_at"] is not None
    assert api.post(f"{ESCALATIONS}{escalation_id}/mark-called/").status_code == 400

    assert len(api.get(ESCALATIONS, {"pending": "true"}).json()["results"]) == 1
    assert len(api.get(ESCALATIONS, {"pending": "false"}).json()["results"]) == 1
    assert api.get(f"{ESCALATIONS}{escalation_id}/").json()["level"] == 2


def test_filtros_por_nivel_reportante_y_servicio(api):
    crear(api, reported_by="usr-a", affected_service="correo")
    nivel2 = crear(api, reported_by="usr-b", assignment_group="nivel-2")
    assert [i["id"] for i in api.get(URL, {"support_level": 2}).json()["results"]] == [nivel2["id"]]
    assert api.get(URL, {"support_level": 9}).status_code == 400
    assert api.get(URL, {"reported_by": "usr-a"}).json()["count"] == 1
    assert api.get(URL, {"affected_service": "correo"}).json()["count"] == 1


# --- Encuesta -----------------------------------------------------------------------------------


def test_encuesta_solo_al_resolver_y_cierra(api):
    data = crear(api)
    survey_url = f"{URL}{data['id']}/survey/"
    assert api.post(survey_url, {"rating": 5}, format="json").status_code == 400

    llevar_a(api, data["id"], Status.ASSIGNED, Status.IN_PROGRESS, Status.RESOLVED)
    assert api.post(survey_url, {"rating": 6}, format="json").status_code == 400
    response = api.post(survey_url, {"rating": 4, "comment": "Rápido"}, format="json")
    assert response.status_code == 201
    assert response.json()["submitted_by"] == "usr-ana"

    detalle = api.get(f"{URL}{data['id']}/").json()
    assert detalle["status"] == Status.CLOSED
    assert detalle["survey"]["rating"] == 4
    assert detalle["closed_at"] is not None

    repetida = api.post(survey_url, {"rating": 1}, format="json")
    assert repetida.status_code == 400
    assert SatisfactionSurvey.objects.count() == 1


def test_detalle_sin_encuesta_devuelve_null(api):
    assert crear(api)["survey"] is None


# --- Notificaciones ------------------------------------------------------------------------------


def test_correo_al_registrar_y_al_resolver(api, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        data = crear(api, reporter_email="ana@empresa.com")
    assert len(mail.outbox) == 1
    assert data["code"] in mail.outbox[0].subject
    assert mail.outbox[0].to == ["ana@empresa.com"]

    with django_capture_on_commit_callbacks(execute=True):
        llevar_a(api, data["id"], Status.ASSIGNED, Status.IN_PROGRESS)
        editar(api, data["id"], status=Status.RESOLVED, resolution_notes="Listo")
    assert len(mail.outbox) == 2
    assert "resuelto" in mail.outbox[1].subject
    assert "Listo" in mail.outbox[1].body
    assert "encuesta" in mail.outbox[1].body


def test_sin_correo_no_se_envia_nada(api, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        crear(api)
    assert mail.outbox == []


def test_escalamiento_avisa_a_la_mesa(api, settings, django_capture_on_commit_callbacks):
    settings.INCIDENT_ALERT_EMAILS = ["mesa@empresa.com"]
    data = crear(api)
    with django_capture_on_commit_callbacks(execute=True):
        api.post(f"{URL}{data['id']}/escalate/", {"reason": "Sin acceso"}, format="json")
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ["mesa@empresa.com"]
    assert "Nivel 2" in mail.outbox[0].subject


def test_notificaciones_desactivadas(api, settings, django_capture_on_commit_callbacks):
    settings.INCIDENT_NOTIFICATIONS_ENABLED = False
    with django_capture_on_commit_callbacks(execute=True):
        crear(api, reporter_email="ana@empresa.com")
    assert mail.outbox == []


def test_un_correo_que_falla_no_rompe_el_registro(api, django_capture_on_commit_callbacks):
    with (
        patch_send_mail(side_effect=OSError("smtp caído")),
        django_capture_on_commit_callbacks(execute=True),
    ):
        data = crear(api, reporter_email="ana@empresa.com")
    assert Incident.objects.filter(pk=data["id"]).exists()


def patch_send_mail(**kwargs):
    return patch("incidents.notifications.send_mail", **kwargs)
