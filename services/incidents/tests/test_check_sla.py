"""Monitor de SLA: alertas de vencimiento y escalamiento automático (Fase 4)."""

from datetime import timedelta
from io import StringIO
from unittest.mock import patch

import pytest
from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from incidents.management.commands.check_sla import SLA_ACTOR, check_sla
from incidents.models import Escalation, Incident, IncidentHistory, Status

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def alertas(settings):
    settings.INCIDENT_ALERT_EMAILS = ["mesa@empresa.com"]


def incidente(due_in, **extra):
    incident = Incident.objects.create(
        title="VPN caída", impact="medio", urgency="media", reported_by="usr-ana", **extra
    )  # P3 = 24 h → aviso con 6 h restantes
    Incident.objects.filter(pk=incident.pk).update(sla_due_at=timezone.now() + due_in)
    incident.refresh_from_db()
    return incident


def test_en_tiempo_no_hace_nada():
    incidente(timedelta(hours=20))
    assert check_sla() == {"warned": 0, "breached": 0, "escalated": 0, "response_overdue": 0}


def test_por_vencer_avisa_una_vez(django_capture_on_commit_callbacks):
    incident = incidente(timedelta(hours=2))
    with django_capture_on_commit_callbacks(execute=True):
        assert check_sla()["warned"] == 1
        assert check_sla()["warned"] == 0  # idempotente
    incident.refresh_from_db()
    assert incident.sla_warning_sent_at is not None
    assert len(mail.outbox) == 1
    assert "por vencer" in mail.outbox[0].subject
    assert IncidentHistory.objects.filter(
        incident=incident, field_name="sla_warning_sent_at", changed_by=SLA_ACTOR
    ).exists()


def test_vencido_marca_avisa_y_escala(django_capture_on_commit_callbacks):
    incident = incidente(timedelta(minutes=-1))
    with django_capture_on_commit_callbacks(execute=True):
        result = check_sla()
    assert result == {"warned": 0, "breached": 1, "escalated": 1, "response_overdue": 0}
    incident.refresh_from_db()
    assert incident.sla_breached_at is not None
    assert incident.sla_warning_sent_at is not None
    assert incident.support_level == 2
    assert incident.assignment_group == "nivel-2"
    escalation = Escalation.objects.get()
    assert escalation.automatic is True
    assert escalation.escalated_by == SLA_ACTOR
    asuntos = sorted(message.subject for message in mail.outbox)
    assert any("SLA vencido" in asunto for asunto in asuntos)
    assert any("Nivel 2" in asunto for asunto in asuntos)
    # Una segunda pasada no vuelve a escalar.
    assert check_sla() == {"warned": 0, "breached": 0, "escalated": 0, "response_overdue": 0}


def test_vencido_en_nivel_3_solo_alerta():
    incident = incidente(timedelta(minutes=-1), assignment_group="nivel-3")
    assert check_sla() == {"warned": 0, "breached": 1, "escalated": 0, "response_overdue": 0}
    incident.refresh_from_db()
    assert incident.support_level == 3


def test_sin_escalamiento_automatico(settings):
    settings.INCIDENT_SLA_AUTO_ESCALATE = False
    incidente(timedelta(minutes=-1))
    assert check_sla() == {"warned": 0, "breached": 1, "escalated": 0, "response_overdue": 0}
    assert Escalation.objects.count() == 0


def test_pausados_y_cerrados_no_cuentan():
    pausado = incidente(timedelta(minutes=-1))
    Incident.objects.filter(pk=pausado.pk).update(
        status=Status.ON_HOLD, sla_paused_at=timezone.now()
    )
    cerrado = incidente(timedelta(minutes=-1))
    Incident.objects.filter(pk=cerrado.pk).update(status=Status.RESOLVED)
    assert check_sla() == {"warned": 0, "breached": 0, "escalated": 0, "response_overdue": 0}


def test_comando_una_pasada():
    incidente(timedelta(minutes=-1))
    out = StringIO()
    call_command("check_sla", stdout=out)
    assert "'breached': 1" in out.getvalue()


def test_comando_loop_negativo():
    with pytest.raises(CommandError):
        call_command("check_sla", "--loop", "-1")


def test_comando_loop_se_detiene_y_sobrevive_a_errores():
    llamadas = []

    def falla_y_detiene():
        llamadas.append(1)
        raise RuntimeError("bd caída")

    class EventoQueSeDetiene:
        def __init__(self):
            self.vueltas = 0

        def is_set(self):
            return self.vueltas >= 2

        def set(self):
            self.vueltas = 2

        def wait(self, _interval):
            self.vueltas += 1

    with (
        patch("incidents.management.commands.check_sla.check_sla", side_effect=falla_y_detiene),
        patch(
            "incidents.management.commands.check_sla.threading.Event",
            return_value=EventoQueSeDetiene(),
        ),
        patch("incidents.management.commands.check_sla.signal.signal"),
    ):
        call_command("check_sla", "--loop", "60")
    assert len(llamadas) == 2
