"""Las copias de los esquemas que viajan en la imagen siguen idénticas a contracts/messages/."""

import json
from pathlib import Path

import pytest

from incidents.messaging.contract import ENVELOPE_PATH, OBSERVED_PATH

REPO = Path(__file__).resolve().parents[3]
CONTRACTS = REPO / "contracts" / "messages"


@pytest.mark.parametrize(
    ("copy", "original"),
    [
        (ENVELOPE_PATH, CONTRACTS / "event-envelope.json"),
        (OBSERVED_PATH, CONTRACTS / "incidents-problems" / "incident-observed.v1.schema.json"),
    ],
)
def test_copia_identica_al_contrato(copy, original):
    if not original.is_file():
        pytest.skip("Fuera del monorepo (p. ej. dentro de la imagen) no hay contracts/.")
    assert json.loads(copy.read_text(encoding="utf-8")) == json.loads(
        original.read_text(encoding="utf-8")
    ), f"Actualiza {copy.name} con `make schemas` tras cambiar el contrato."
