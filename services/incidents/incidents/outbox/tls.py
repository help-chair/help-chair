"""TLS de NATS (mTLS) desde el entorno del proceso, sin registrar su configuración."""

import os
import ssl
from pathlib import Path
from urllib.parse import urlsplit


class BrokerTLSConfigurationError(ValueError):
    """Configuración de TLS inválida; el mensaje nunca contiene valores."""


def broker_tls_options(url: str) -> dict:
    """Devuelve opciones estrictas de nats-py o conserva el transporte sin TLS."""
    enabled = os.environ.get("BROKER_TLS_ENABLED", "").strip().lower()
    if enabled not in ("", "false", "true"):
        raise BrokerTLSConfigurationError("BROKER_TLS_ENABLED debe ser true o false.")
    try:
        parsed = urlsplit(url)
        valid_url = bool(parsed.hostname) and parsed.port != 0
    except ValueError:
        raise BrokerTLSConfigurationError("BROKER_URL no es válida.") from None
    if enabled != "true":
        if parsed.scheme == "tls":
            raise BrokerTLSConfigurationError("Una URL TLS requiere BROKER_TLS_ENABLED=true.")
        return {}
    if parsed.scheme != "tls" or not valid_url:
        raise BrokerTLSConfigurationError("BROKER_TLS_ENABLED requiere BROKER_URL con tls://.")

    paths = {}
    for name in ("BROKER_TLS_CA", "BROKER_TLS_CERT", "BROKER_TLS_KEY"):
        try:
            path = Path(os.environ.get(name, ""))
            valid_file = path.is_absolute() and path.is_file()
        except (OSError, ValueError):
            valid_file = False
        if not valid_file:
            raise BrokerTLSConfigurationError(f"{name} requiere un archivo absoluto existente.")
        paths[name] = str(path)

    def no_password():
        # Las claves cifradas no deben abrir una petición interactiva en un worker.
        raise ValueError("No se admite una clave TLS que requiera contraseña interactiva.")

    try:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_verify_locations(cafile=paths["BROKER_TLS_CA"])
        context.load_cert_chain(
            certfile=paths["BROKER_TLS_CERT"], keyfile=paths["BROKER_TLS_KEY"], password=no_password
        )
    except (OSError, ValueError):
        raise BrokerTLSConfigurationError(
            "No se pudo cargar la identidad TLS del broker."
        ) from None
    return {"tls": context, "tls_handshake_first": True}
