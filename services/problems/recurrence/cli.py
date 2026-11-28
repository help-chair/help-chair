"""Límites del CLI offline: diagnósticos fijos, entorno explícito y salida privada."""

import json
import os
from pathlib import Path

from recurrence.validation import ObservationError, reference


def required(name):
    value = os.environ.get(name)
    if not value:
        raise ObservationError(name)
    return value


def company():
    return reference(required("PATTERNS_COMPANY_REF"))


def positive(name):
    value = required(name)
    if not value.isascii() or not value.isdecimal() or len(value) > 9 or int(value) < 1:
        raise ObservationError(name)
    return int(value)


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ObservationError("invalid-json")
        result[key] = value
    return result


def _constant(value):
    raise ObservationError("invalid-json")


def load_message(path):
    # Cota del instrumento local, no un nuevo límite del contrato compartido.
    with Path(path).open("rb") as source:
        data = source.read(65537)
    if len(data) > 65536:
        raise ObservationError("offline-input-too-large")
    return json.loads(data.decode("utf-8"), object_pairs_hook=_object, parse_constant=_constant)


def private_result(path, result):
    # Creación exclusiva: no sobrescribe archivos existentes ni sigue symlinks.
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as target:
        json.dump(result, target, ensure_ascii=True, sort_keys=True)
        target.write("\n")
