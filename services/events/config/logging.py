"""DEBUG - Logs en JSON por stdout (contrato mínimo de servicio)."""

import json
import logging
import os

from .correlation import correlation_id_context

# Atributos que trae todo LogRecord; lo demás viene de `extra=` y se agrega al JSON.
_STANDARD_ATTRS = set(vars(logging.LogRecord("", 0, "", 0, "", (), None))) | {
    "message",
    "asctime",
    "taskName",
}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "service": os.environ.get("SERVICE_NAME", "events"),
            "message": record.getMessage(),
            "correlation_id": correlation_id_context.get(),
        }
        for key, value in vars(record).items():
            if key not in _STANDARD_ATTRS and key not in payload:
                payload[key] = value
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)
