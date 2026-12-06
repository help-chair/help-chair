"""CLI original de operador: entrada JSON acotada e ingesta/detección reales."""

import io
import json
from datetime import UTC, datetime
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from recurrence.detection import POLICY
from recurrence.models import IncidentObservation, ProcessedObservation

pytestmark = pytest.mark.django_db
NOW = datetime(2026, 11, 25, 12, tzinfo=UTC)


@pytest.fixture
def operator_input(tmp_path, monkeypatch):
    for name, value in {
        "PATTERNS_COMPANY_REF": "empresa-sintetica-cli",
        "PATTERNS_PRODUCER": "incidents",
        "PATTERNS_POLICY": POLICY,
        "PATTERNS_THRESHOLD": "1",
        "PATTERNS_WINDOW_DAYS": "1",
    }.items():
        monkeypatch.setenv(name, value)
    stamp = NOW.isoformat().replace("+00:00", "Z")
    message = {
        "id": str(uuid4()),
        "type": "incident.observed",
        "version": 1,
        "origin": "incidents",
        "timestamp": stamp,
        "occurred_at": stamp,
        "correlation_id": None,
        "payload": {
            "company_ref": "empresa-sintetica-cli",
            "incident_ref": "1",
            "created_at": stamp,
            "affected_service": "servicio-sintetico",
        },
    }
    source = tmp_path / "input.json"
    source.write_text(json.dumps(message))
    return source


def test_operator_ingestion_requires_confirmation_and_deduplicates_before_detection(
    operator_input, tmp_path
):
    with pytest.raises(CommandError, match="^Observation rejected; details suppressed.$"):
        call_command("observe_incident", str(operator_input))
    assert not IncidentObservation.objects.exists()
    for expected in ["accepted", "duplicate-message"]:
        stdout = io.StringIO()
        with patch("django.utils.timezone.now", return_value=NOW):
            call_command(
                "observe_incident", str(operator_input), verified_input=True, stdout=stdout
            )
        assert stdout.getvalue().strip() == expected
    assert IncidentObservation.objects.count() == ProcessedObservation.objects.count() == 1
    output, stdout = tmp_path / "result.json", io.StringIO()
    call_command(
        "detect_patterns",
        as_of=NOW.isoformat().replace("+00:00", "Z"),
        output=str(output),
        stdout=stdout,
    )
    assert stdout.getvalue().strip() == "candidates=1"
    assert json.loads(output.read_text())["candidates"][0]["count"] == 1
    assert output.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize(
    "raw",
    [
        b"\xff",
        b'{"private-input":NaN}',
        b'{"private-input":Infinity}',
        b'{"private-input":-Infinity}',
        b'{"id":1,"id":2}',
        b" " * 65537,
    ],
)
def test_bad_operator_input_is_bounded_sanitized_and_never_persisted(operator_input, raw):
    operator_input.write_bytes(raw)
    with pytest.raises(
        CommandError, match="^Observation rejected; details suppressed.$"
    ) as failure:
        call_command("observe_incident", str(operator_input), verified_input=True)
    assert "private-input" not in str(failure.value)
    assert IncidentObservation.objects.count() == ProcessedObservation.objects.count() == 0


@pytest.mark.parametrize("name", ["PATTERNS_COMPANY_REF", "PATTERNS_PRODUCER"])
def test_missing_trusted_operator_context_fails_without_persistence(
    operator_input, monkeypatch, name
):
    monkeypatch.delenv(name)
    with pytest.raises(CommandError, match="^Observation rejected; details suppressed.$"):
        call_command("observe_incident", str(operator_input), verified_input=True)
    assert IncidentObservation.objects.count() == ProcessedObservation.objects.count() == 0


def test_missing_source_file_fails_without_path_disclosure(operator_input):
    operator_input.unlink()
    with pytest.raises(CommandError, match="^Observation rejected; details suppressed.$"):
        call_command("observe_incident", str(operator_input), verified_input=True)
    assert IncidentObservation.objects.count() == ProcessedObservation.objects.count() == 0
