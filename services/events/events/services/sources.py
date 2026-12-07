"""Claves de API de las fuentes de eventos (ingesta por webhook con la cabecera X-API-Key).

Solo las fuentes WEBHOOK y SERVICE (sistemas que llaman por HTTP) usan clave. El servidor la
genera con el formato `hcev_` + 43 caracteres aleatorios, la entrega una sola vez (al crear la
fuente o al rotarla) y guarda únicamente su hash SHA-256, que es único. Una fuente inactiva no
acepta su clave; al reactivarla vuelve a servir la misma.
"""

import hashlib
import secrets

from django.utils import timezone

from ..models import EventSource
from ..models.choices import SourceKind

API_KEY_HEADER = "X-API-Key"
API_KEY_PREFIX = "hcev_"
KEYED_KINDS = frozenset({SourceKind.WEBHOOK, SourceKind.SERVICE})


def uses_api_key(kind) -> bool:
    """True si las fuentes de ese tipo se autentican con clave de API."""
    return kind in KEYED_KINDS


def hash_api_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def issue_api_key(source: EventSource) -> str:
    """Asigna una clave nueva a la fuente (sin guardarla) y devuelve el texto en claro."""
    api_key = API_KEY_PREFIX + secrets.token_urlsafe(32)
    source.api_key_hash = hash_api_key(api_key)
    return api_key


def source_for_api_key(api_key: str) -> EventSource | None:
    """Fuente activa dueña de la clave, o None si la clave no es válida."""
    if not api_key or not api_key.startswith(API_KEY_PREFIX):
        return None
    source = EventSource.objects.filter(
        api_key_hash=hash_api_key(api_key), is_active=True, kind__in=KEYED_KINDS
    ).first()
    if source is not None:
        now = timezone.now()
        EventSource.objects.filter(pk=source.pk).update(last_used_at=now)
        source.last_used_at = now
    return source
