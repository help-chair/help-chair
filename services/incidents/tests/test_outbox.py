"""Publicación de incident.observed: outbox, relay y comando (issue #444).

No hace falta broker: el publicador se sustituye por uno de mentira. Los valores
(empresa-demo, nats://127.0.0.1:4222) son de prueba.
"""

import importlib.util
import json
from datetime import timedelta
from io import StringIO
from pathlib import Path
from unittest import mock

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from incidents.models import Incident, OutboxMessage, OutboxStatus
from incidents.outbox import (
    TransientPublishError,
    drain,
    encode,
    envelope,
    get_publisher,
    publish_pending,
)
from incidents.outbox.messages import build_payload
from incidents.outbox.tls import BrokerTLSConfigurationError, broker_tls_options

pytestmark = pytest.mark.django_db

VALIDATE = Path(__file__).resolve().parents[3] / "contracts/messages/incidents-problems/validate.py"


@pytest.fixture(autouse=True)
def _config(settings):
    settings.COMPANY_REF = "empresa-demo"
    settings.OBSERVED_SUBJECT = "incidents.incident.observed"
    settings.BROKER_URL = "nats://127.0.0.1:4222"


def crear(**extra) -> Incident:
    data = {
        "title": "Nómina no abre",
        "impact": "medio",
        "urgency": "alta",
        "reported_by": "u1",
        "affected_service": "nomina",
    }
    return Incident.objects.create(**{**data, **extra})


class FakePublisher:
    def __init__(self, fail_with=None):
        self.sent = []
        self.fail_with = fail_with

    def publish(self, subject, body, *, message_id):
        if self.fail_with:
            raise self.fail_with
        self.sent.append((subject, json.loads(body), message_id))


# --- escritura en el outbox -----------------------------------------------------------------
def test_crear_un_incidente_deja_un_mensaje_pendiente():
    incident = crear(source_event_id="evt-1")
    message = OutboxMessage.objects.get()
    assert message.status == OutboxStatus.PENDING
    assert message.message_type == "incident.observed"
    assert message.subject == "incidents.incident.observed"
    assert message.aggregate_id == incident.pk
    assert message.payload["incident_ref"] == str(incident.pk)
    assert message.payload["company_ref"] == "empresa-demo"
    assert message.payload["affected_service"] == "nomina"
    assert message.payload["source_event_id"] == "evt-1"
    assert message.occurred_at == incident.created_at


def test_editar_el_incidente_no_crea_otro_mensaje():
    incident = crear()
    incident.title = "Nómina sigue sin abrir"
    incident.save()
    assert OutboxMessage.objects.count() == 1


def test_sin_servicio_afectado_no_hay_mensaje():
    crear(affected_service="")
    crear(affected_service="   ")
    assert OutboxMessage.objects.count() == 0


def test_sin_empresa_no_hay_mensaje(settings):
    settings.COMPANY_REF = ""
    crear()
    assert OutboxMessage.objects.count() == 0


def test_source_event_id_vacio_se_omite():
    crear(source_event_id="")
    assert "source_event_id" not in OutboxMessage.objects.get().payload


def test_el_servicio_se_guarda_sin_espacios_exteriores():
    crear(affected_service="  nomina ")
    assert OutboxMessage.objects.get().payload["affected_service"] == "nomina"


def test_los_datos_de_ejemplo_no_se_publican():
    call_command("loaddata", "incidentes_ejemplo", verbosity=0)
    assert Incident.objects.exists()
    assert OutboxMessage.objects.count() == 0


def test_build_payload_rechaza_empresa_demasiado_larga():
    assert build_payload(crear(), "x" * 65) is None


# --- sobre común y contrato ---------------------------------------------------------------
def test_el_sobre_cumple_el_contrato_de_incidencias_a_problemas():
    if not VALIDATE.exists():
        pytest.skip("contracts/ no está disponible fuera del monorepo")
    spec = importlib.util.spec_from_file_location("incident_contract", VALIDATE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    crear(source_event_id="evt-1")
    message = OutboxMessage.objects.get()
    document = json.loads(encode(envelope(message)))
    assert module.validate(document) == []


def test_el_timestamp_es_la_primera_publicacion_y_no_cambia_al_reintentar():
    crear()
    message = OutboxMessage.objects.get()
    first = envelope(message, published_at=timezone.now())
    later = envelope(message, published_at=timezone.now() + timedelta(minutes=5))
    assert first["timestamp"] == later["timestamp"]
    assert first["occurred_at"] <= first["timestamp"]
    assert first["origin"] == "incidents" and first["version"] == 1


# --- relay -----------------------------------------------------------------------------------
def test_publica_los_pendientes_y_los_marca():
    crear()
    crear(affected_service="correo")
    publisher = FakePublisher()
    result = publish_pending(publisher)
    assert result.published == 2
    assert [item[0] for item in publisher.sent] == ["incidents.incident.observed"] * 2
    assert not OutboxMessage.objects.exclude(status=OutboxStatus.PUBLISHED).exists()
    assert publisher.sent[0][2] == publisher.sent[0][1]["id"]  # Nats-Msg-Id = id del sobre


def test_si_el_broker_cae_el_mensaje_sigue_pendiente_sin_penalizar_a_failed(settings):
    crear()
    result = drain(FakePublisher(fail_with=TransientPublishError("caído")))
    message = OutboxMessage.objects.get()
    assert result.broker_unavailable
    assert message.status == OutboxStatus.PENDING
    assert "caído" in message.last_error


def test_falla_permanente_se_reprograma_y_al_limite_pasa_a_failed():
    crear()
    broken = FakePublisher(fail_with=ValueError("mensaje inválido"))
    publish_pending(broken, max_attempts=2)
    message = OutboxMessage.objects.get()
    assert message.status == OutboxStatus.PENDING
    assert message.next_attempt_at > timezone.now()

    OutboxMessage.objects.update(next_attempt_at=timezone.now() - timedelta(seconds=1))
    result = publish_pending(broken, max_attempts=2)
    assert result.failed == 1
    assert OutboxMessage.objects.get().status == OutboxStatus.FAILED


def test_los_mensajes_no_vencidos_no_se_publican():
    crear()
    OutboxMessage.objects.update(next_attempt_at=timezone.now() + timedelta(hours=1))
    publisher = FakePublisher()
    assert publish_pending(publisher).processed == 0
    assert publisher.sent == []


# --- comando y configuración -------------------------------------------------------------------
def test_comando_publica_un_pase():
    crear()
    publisher = FakePublisher()
    manager = mock.MagicMock()
    manager.__enter__.return_value = publisher
    out = StringIO()
    with mock.patch(
        "incidents.management.commands.publish_outbox.get_publisher", return_value=manager
    ):
        call_command("publish_outbox", stdout=out)
    assert "Publicados: 1" in out.getvalue()


def test_comando_falla_con_aviso_si_no_hay_broker(settings):
    settings.BROKER_URL = ""
    crear()
    with pytest.raises(CommandError, match="PENDING"):
        call_command("publish_outbox")
    assert OutboxMessage.objects.get().status == OutboxStatus.PENDING


def test_get_publisher_valida_la_url(settings):
    settings.BROKER_URL = ""
    with pytest.raises(ImproperlyConfigured):
        get_publisher()
    with pytest.raises(ImproperlyConfigured):
        get_publisher("http://localhost:4222")
    assert get_publisher("nats://127.0.0.1:4222").url == "nats://127.0.0.1:4222"


def test_tls_sin_activar_no_agrega_opciones(monkeypatch):
    monkeypatch.delenv("BROKER_TLS_ENABLED", raising=False)
    assert broker_tls_options("nats://127.0.0.1:4222") == {}
    with pytest.raises(BrokerTLSConfigurationError):
        broker_tls_options("tls://broker:4222")
