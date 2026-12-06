"""Publicación de `incident.observed` hacia Problemas con el patrón *outbox* (issue #444).

- messages: escribe el mensaje en la transacción del incidente y arma el sobre común.
- relay: publica los pendientes con reintentos (interfaz `Publisher`).
- jetstream: publicador de NATS JetStream.
- tls: identidad mTLS del cliente, tomada del entorno.
"""

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from .messages import OBSERVED, encode, enqueue_observed, envelope
from .relay import Publisher, RelayResult, TransientPublishError, drain, publish_pending


def get_publisher(url=None):
    """Publicador JetStream. No conecta: eso pasa al entrar al contexto (`with ... as p`)."""
    url = url or settings.BROKER_URL
    if not url:
        raise ImproperlyConfigured("Falta BROKER_URL (ver .env.example).")
    if not url.startswith(("nats://", "tls://")):
        raise ImproperlyConfigured("BROKER_URL debe empezar con nats:// o tls://.")
    from .jetstream import JetStreamPublisher

    return JetStreamPublisher(url)


__all__ = [
    "OBSERVED",
    "Publisher",
    "RelayResult",
    "TransientPublishError",
    "drain",
    "encode",
    "enqueue_observed",
    "envelope",
    "get_publisher",
    "publish_pending",
]
