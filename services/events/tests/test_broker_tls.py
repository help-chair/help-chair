"""Pruebas de transporte sin broker ni base de datos."""

import asyncio
import ssl
from unittest.mock import AsyncMock, Mock

import pytest

from events import broker_tls
from events.management.commands.consume_access_events import Command
from events.outbox.jetstream import BrokerUnavailable, JetStreamPublisher


@pytest.fixture(autouse=True)
def clean_tls_environment(monkeypatch):
    for name in ("BROKER_TLS_ENABLED", "BROKER_TLS_CA", "BROKER_TLS_CERT", "BROKER_TLS_KEY"):
        monkeypatch.delenv(name, raising=False)


def test_disabled_preserves_legacy_transport():
    assert broker_tls.broker_tls_options("nats://broker:4222") == {}


@pytest.mark.parametrize("enabled", [None, "false", "invalid"])
def test_tls_cannot_be_implicitly_enabled_or_misconfigured(monkeypatch, enabled):
    if enabled is not None:
        monkeypatch.setenv("BROKER_TLS_ENABLED", enabled)
    with pytest.raises(broker_tls.BrokerTLSConfigurationError):
        broker_tls.broker_tls_options("tls://broker:4222")


@pytest.mark.parametrize("url", ["nats://broker:4222", "tls://", "tls://broker:invalid"])
def test_enabled_requires_tls_url(monkeypatch, url):
    monkeypatch.setenv("BROKER_TLS_ENABLED", "true")
    with pytest.raises(broker_tls.BrokerTLSConfigurationError):
        broker_tls.broker_tls_options(url)


@pytest.fixture
def tls_files(monkeypatch, tmp_path):
    monkeypatch.setenv("BROKER_TLS_ENABLED", "true")
    paths = {}
    for name in ("BROKER_TLS_CA", "BROKER_TLS_CERT", "BROKER_TLS_KEY"):
        path = tmp_path / name
        path.touch()  # Vacíos: no se almacenan certificados o claves de prueba.
        monkeypatch.setenv(name, str(path))
        paths[name] = str(path)
    return paths


@pytest.mark.parametrize("name", ["BROKER_TLS_CA", "BROKER_TLS_CERT", "BROKER_TLS_KEY"])
@pytest.mark.parametrize("value", [None, "relative.pem", "/missing/broker-tls-file.pem"])
def test_every_tls_file_is_required_and_absolute(monkeypatch, tls_files, name, value):
    if value is None:
        monkeypatch.delenv(name)
    else:
        monkeypatch.setenv(name, value)
    with pytest.raises(broker_tls.BrokerTLSConfigurationError, match=name):
        broker_tls.broker_tls_options("tls://broker:4222")


def test_context_verifies_peer_hostname_and_requires_client_identity(monkeypatch, tls_files):
    load_ca, load_cert = Mock(), Mock()
    monkeypatch.setattr(ssl.SSLContext, "load_verify_locations", load_ca)
    monkeypatch.setattr(ssl.SSLContext, "load_cert_chain", load_cert)
    options = broker_tls.broker_tls_options("tls://broker:4222")
    context = options["tls"]
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True
    assert context.minimum_version == ssl.TLSVersion.TLSv1_2
    assert options["tls_handshake_first"] is True
    load_ca.assert_called_once_with(cafile=tls_files["BROKER_TLS_CA"])
    assert load_cert.call_args.kwargs["certfile"] == tls_files["BROKER_TLS_CERT"]
    assert load_cert.call_args.kwargs["keyfile"] == tls_files["BROKER_TLS_KEY"]
    with pytest.raises(ValueError):
        load_cert.call_args.kwargs["password"]()


def test_invalid_certificates_fail_without_values(tls_files):
    with pytest.raises(broker_tls.BrokerTLSConfigurationError) as caught:
        broker_tls.broker_tls_options("tls://broker:4222")
    assert all(path not in str(caught.value) for path in tls_files.values())
    assert caught.value.__suppress_context__


def test_publisher_passes_tls_options_to_nats(monkeypatch, settings):
    import nats

    context = object()
    options = {"tls": context, "tls_handshake_first": True}
    monkeypatch.setattr("events.outbox.jetstream.broker_tls_options", lambda _url: options)
    connect = AsyncMock()
    monkeypatch.setattr(nats, "connect", connect)
    publisher = JetStreamPublisher("tls://broker:4222")
    asyncio.run(publisher._connect())
    assert connect.call_args.kwargs["tls"] is context
    assert connect.call_args.kwargs["tls_handshake_first"] is True


def test_invalid_config_never_connects(monkeypatch, settings):
    import nats

    monkeypatch.setenv("BROKER_TLS_ENABLED", "true")
    connect = AsyncMock()
    monkeypatch.setattr(nats, "connect", connect)
    with pytest.raises(broker_tls.BrokerTLSConfigurationError):
        asyncio.run(JetStreamPublisher("tls://broker:4222")._connect())
    connect.assert_not_called()


def test_failed_connect_closes_loop_and_sanitizes_error(monkeypatch, settings):
    import nats

    monkeypatch.setattr(nats, "connect", AsyncMock(side_effect=OSError("sensitive-detail")))
    publisher = JetStreamPublisher("nats://broker:4222")
    with pytest.raises(BrokerUnavailable) as caught:
        with publisher:
            pass
    assert "sensitive-detail" not in str(caught.value)
    assert publisher._loop is None
    assert caught.value.__suppress_context__


def test_consumer_passes_tls_options_and_closes_connection(monkeypatch, settings):
    import nats

    settings.BROKER_URL = "tls://broker:4222"
    context = object()
    monkeypatch.setattr(
        "events.management.commands.consume_access_events.broker_tls_options",
        lambda _url: {"tls": context, "tls_handshake_first": True},
    )
    connection = AsyncMock()
    # Termina antes del bucle infinito; finally debe cerrar la conexión.
    connection.jetstream = Mock(side_effect=RuntimeError("stop-consumer-test"))
    connect = AsyncMock(return_value=connection)
    monkeypatch.setattr(nats, "connect", connect)
    with pytest.raises(RuntimeError, match="stop-consumer-test"):
        asyncio.run(Command()._consume(batch_size=1, timeout=1))
    assert connect.call_args.kwargs["tls"] is context
    assert connect.call_args.kwargs["tls_handshake_first"] is True
    connection.close.assert_awaited_once()


def test_consumer_invalid_config_never_connects(monkeypatch, settings):
    import nats
    from django.core.management.base import CommandError

    settings.BROKER_URL = "tls://broker:4222"
    monkeypatch.setenv("BROKER_TLS_ENABLED", "true")
    connect = AsyncMock()
    monkeypatch.setattr(nats, "connect", connect)
    with pytest.raises(CommandError):
        asyncio.run(Command()._consume(batch_size=1, timeout=1))
    connect.assert_not_called()
