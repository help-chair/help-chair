"""Pruebas de transporte sin broker ni base de datos."""

import ssl
from unittest.mock import AsyncMock, Mock

import pytest

from core import broker_tls
from core.management.commands.publicar_eventos import PublicadorNats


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


def test_publisher_passes_tls_options_to_nats(monkeypatch):
    import nats

    context = object()
    options = {"tls": context, "tls_handshake_first": True}
    monkeypatch.setattr(
        "core.management.commands.publicar_eventos.broker_tls_options", lambda _url: options
    )
    connect = AsyncMock()
    monkeypatch.setattr(nats, "connect", connect)
    with PublicadorNats("tls://broker:4222"):
        pass
    assert connect.call_args.kwargs["tls"] is context
    assert connect.call_args.kwargs["tls_handshake_first"] is True


def test_invalid_config_never_connects(monkeypatch):
    import nats

    monkeypatch.setenv("BROKER_TLS_ENABLED", "true")
    connect = AsyncMock()
    monkeypatch.setattr(nats, "connect", connect)
    with pytest.raises(broker_tls.BrokerTLSConfigurationError):
        with PublicadorNats("tls://broker:4222"):
            pass
    connect.assert_not_called()


def test_failed_connect_closes_loop_and_sanitizes_error(monkeypatch):
    import nats
    from django.core.management.base import CommandError

    monkeypatch.setattr(nats, "connect", AsyncMock(side_effect=OSError("sensitive-detail")))
    publisher = PublicadorNats("nats://broker:4222")
    with pytest.raises(CommandError) as caught:
        with publisher:
            pass
    assert "sensitive-detail" not in str(caught.value)
    assert publisher._bucle.is_closed()
    assert caught.value.__suppress_context__
