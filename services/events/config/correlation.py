"""Contexto de correlación de una petición HTTP."""

from contextvars import ContextVar
from uuid import UUID, uuid4

correlation_id_context: ContextVar[str | None] = ContextVar("correlation_id", default=None)


def resolve_correlation_id(value: str | None) -> str:
    """Normaliza un UUID de cabecera o genera uno nuevo para entradas inválidas."""
    candidate = (value or "").strip()
    if not candidate or len(candidate) > 36:
        return str(uuid4())
    try:
        return str(UUID(candidate))
    except ValueError:
        return str(uuid4())
