"""Pruebas del comando `manage.py publicar_eventos`.

`test_outbox.py` cubre la lógica de la bandeja de salida con un publicador de
mentiras. Aquí se cubre el comando en sí: qué hace sin `BROKER_URL`, qué informa
cuando no hay nada pendiente y cómo reporta un broker que se cae a media tanda.

La conexión real con NATS no se prueba aquí: necesita un broker levantado y se
verifica a mano contra el compose.
"""

import pytest
from django.core.management import CommandError, call_command
from django.utils import timezone

from core.models import OutboxMessage

MODULO = "core.management.commands.publicar_eventos"


class PublicadorFalso:
    """Reemplaza a `PublicadorNats` sin tocar la red."""

    def __init__(self, *_args, **_kwargs):
        self.enviados = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def __call__(self, subject, cuerpo, cabeceras):
        self.enviados.append((subject, cuerpo, cabeceras))


class PublicadorQueTruena(PublicadorFalso):
    def __call__(self, subject, cuerpo, cabeceras):
        raise RuntimeError("el broker se cayó")


class ConexionQueTruena(PublicadorFalso):
    def __enter__(self):
        raise RuntimeError("no hay broker")


@pytest.fixture
def pendiente(db):
    return OutboxMessage.objects.create(
        type="access.login.fallido",
        payload={"identificador": "ana@empresa-demo.mx", "intentos": 1, "ip": "10.0.0.1"},
        occurred_at=timezone.now(),
    )


@pytest.mark.django_db
def test_sin_broker_url_el_comando_avisa_y_no_toca_nada(settings, pendiente):
    settings.BROKER_URL = ""

    with pytest.raises(CommandError, match="BROKER_URL"):
        call_command("publicar_eventos")

    pendiente.refresh_from_db()
    assert pendiente.published_at is None


@pytest.mark.django_db
def test_publica_los_pendientes_y_los_marca(settings, monkeypatch, pendiente, capsys):
    settings.BROKER_URL = "nats://localhost:4222"
    monkeypatch.setattr(f"{MODULO}.PublicadorNats", PublicadorFalso)

    call_command("publicar_eventos")

    pendiente.refresh_from_db()
    assert pendiente.published_at is not None
    assert "Publicados 1" in capsys.readouterr().out


@pytest.mark.django_db
def test_sin_pendientes_lo_dice_y_no_falla(settings, monkeypatch, capsys):
    settings.BROKER_URL = "nats://localhost:4222"
    monkeypatch.setattr(f"{MODULO}.PublicadorNats", PublicadorFalso)

    call_command("publicar_eventos")

    assert "Sin eventos pendientes" in capsys.readouterr().out


@pytest.mark.django_db
def test_si_no_se_puede_conectar_el_evento_sigue_pendiente(settings, monkeypatch, pendiente):
    settings.BROKER_URL = "nats://localhost:4222"
    monkeypatch.setattr(f"{MODULO}.PublicadorNats", ConexionQueTruena)

    with pytest.raises(CommandError):
        call_command("publicar_eventos")

    pendiente.refresh_from_db()
    assert pendiente.published_at is None


@pytest.mark.django_db
def test_si_el_broker_truena_a_media_tanda_el_evento_sigue_pendiente(
    settings, monkeypatch, pendiente
):
    settings.BROKER_URL = "nats://localhost:4222"
    monkeypatch.setattr(f"{MODULO}.PublicadorNats", PublicadorQueTruena)

    with pytest.raises(CommandError):
        call_command("publicar_eventos")

    pendiente.refresh_from_db()
    assert pendiente.published_at is None


@pytest.mark.django_db
def test_el_lote_limita_cuantos_se_publican_por_pase(settings, monkeypatch, capsys):
    settings.BROKER_URL = "nats://localhost:4222"
    monkeypatch.setattr(f"{MODULO}.PublicadorNats", PublicadorFalso)
    for numero in range(5):
        OutboxMessage.objects.create(
            type="access.login.fallido",
            payload={
                "identificador": f"u{numero}@empresa-demo.mx",
                "intentos": 1,
                "ip": "1.2.3.4",
            },
            occurred_at=timezone.now(),
        )

    call_command("publicar_eventos", "--lote", "2")

    assert "Publicados 2" in capsys.readouterr().out
    assert OutboxMessage.objects.filter(published_at__isnull=True).count() == 3
