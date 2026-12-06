"""Cortes N/T, aislamiento, CLI privado y snapshot PostgreSQL real."""

import io
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event
from unittest.mock import patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import close_old_connections, connection, transaction

from problems.models import Problem, ProblemIncident
from recurrence.cli import positive
from recurrence.detection import POLICY, detect
from recurrence.models import IncidentObservation
from recurrence.observations import company_lock
from recurrence.validation import ObservationError

NOW = datetime(2026, 11, 25, 12, tzinfo=UTC)
COMPANY = "empresa-sintetica-38"


def observation(ref="1", *, service="servicio-sintetico", company=COMPANY, at=NOW, received=NOW):
    return IncidentObservation.objects.create(
        company_ref=company,
        incident_ref=ref,
        affected_service=service,
        occurred_at=at,
        received_at=received,
        payload_digest="a" * 64,
    )


def evaluate(threshold=2, days=1, at=NOW, company=COMPANY, policy=POLICY):
    return detect(
        company_ref=company, threshold=threshold, window_days=days, as_of=at, policy=policy
    )


@pytest.mark.django_db
@pytest.mark.parametrize("count", [1, 2, 3])
def test_distinct_incident_threshold_is_repeatable_without_domain_writes(count):
    for index in range(count):
        observation(str(index + 1))
    result = evaluate()
    assert len(result["candidates"]) == int(count >= 2)
    if count >= 2:
        assert result["candidates"][0]["count"] == count
    assert result == evaluate()
    assert Problem.objects.count() == ProblemIncident.objects.count() == 0


@pytest.mark.django_db
def test_exact_window_excludes_start_and_late_receipt_and_future_occurrence():
    microsecond, start = timedelta(microseconds=1), NOW - timedelta(days=1)
    for index, at in enumerate([start - microsecond, start, start + microsecond, NOW]):
        observation(str(index + 1), at=at)
    observation("5", received=NOW + microsecond)
    observation("6", at=NOW + microsecond, received=NOW + microsecond)
    assert evaluate()["candidates"][0]["incident_refs"] == ["3", "4"]
    assert evaluate(at=NOW + microsecond)["candidates"][0]["incident_refs"] == ["4", "5", "6"]
    assert evaluate()["window_start_exclusive"] == start.isoformat()
    assert evaluate()["as_of_inclusive"] == NOW.isoformat()


@pytest.mark.django_db
def test_exact_service_order_company_separation_and_time_extrema():
    for ref, service in [("10", "b"), ("2", "b"), ("3", "B"), ("4", "b otro")]:
        observation(ref, service=service, at=NOW - timedelta(hours=int(ref)))
    observation(company="otra-empresa")
    groups = evaluate(threshold=1)["candidates"]
    assert [group["service"] for group in groups] == ["B", "b", "b otro"]
    assert groups[1]["incident_refs"] == ["2", "10"]
    assert groups[1]["first_occurred_at"] == (NOW - timedelta(hours=10)).isoformat()
    assert groups[1]["last_occurred_at"] == (NOW - timedelta(hours=2)).isoformat()
    assert evaluate(company="otra-empresa")["candidates"] == []
    assert evaluate(threshold=1, company="otra-empresa")["candidates"][0]["count"] == 1


@pytest.mark.parametrize(
    "threshold,days", [(True, 1), (0, 1), (-1, 1), (1.5, 1), (1, True), (1, 0), (1, -1), (1, "1")]
)
def test_invalid_parameters_fail_before_database_query(threshold, days):
    with pytest.raises(ObservationError):
        evaluate(threshold=threshold, days=days)


def test_invalid_policy_time_company_and_overflow():
    for kwargs in [
        {"policy": "causa"},
        {"at": NOW.replace(tzinfo=None)},
        {"days": 10**10},
        {"company": "x\x00"},
    ]:
        with pytest.raises(ObservationError):
            evaluate(**kwargs)


@pytest.mark.parametrize("value", ["", "0", "-1", "true", "1.0", " 1", "١", "9" * 10])
def test_cli_positive_parameter_format(monkeypatch, value):
    monkeypatch.setenv("PATTERNS_THRESHOLD", value)
    with pytest.raises(ObservationError):
        positive("PATTERNS_THRESHOLD")


@pytest.mark.django_db(transaction=True)
def test_detector_waits_for_committed_company_snapshot():
    assert connection.vendor == "postgresql"
    locked, release, attempting = Event(), Event(), Event()

    def writer():
        close_old_connections()
        try:
            with transaction.atomic():
                company_lock(COMPANY)
                observation("1")
                locked.set()
                assert release.wait(10)
                observation("2")
        finally:
            close_old_connections()

    def reader():
        close_old_connections()
        try:

            def signal(company):
                attempting.set()
                company_lock(company)

            with patch("recurrence.detection.company_lock", side_effect=signal):
                return evaluate()
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        writing = pool.submit(writer)
        assert locked.wait(10)
        reading = pool.submit(reader)
        try:
            assert attempting.wait(10) and not reading.done()
        finally:
            release.set()
        writing.result(timeout=15)
        result = reading.result(timeout=15)
    assert result["candidates"][0]["incident_refs"] == ["1", "2"]


@pytest.mark.django_db
def test_command_private_output_no_overwrite_and_sanitized_errors(tmp_path, monkeypatch):
    for name, value in {
        "PATTERNS_COMPANY_REF": COMPANY,
        "PATTERNS_POLICY": POLICY,
        "PATTERNS_THRESHOLD": "1",
        "PATTERNS_WINDOW_DAYS": "1",
    }.items():
        monkeypatch.setenv(name, value)
    observation()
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
    original = output.read_bytes()
    with pytest.raises(CommandError, match="^Detection failed; details suppressed.$"):
        call_command("detect_patterns", as_of="invalid-private-input", output=str(output))
    with pytest.raises(CommandError, match="details suppressed"):
        call_command(
            "detect_patterns", as_of=NOW.isoformat().replace("+00:00", "Z"), output=str(output)
        )
    assert output.read_bytes() == original
    monkeypatch.delenv("PATTERNS_POLICY")
    with pytest.raises(CommandError, match="details suppressed"):
        call_command(
            "detect_patterns",
            as_of=NOW.isoformat().replace("+00:00", "Z"),
            output=str(tmp_path / "absent.json"),
        )
    assert not (tmp_path / "absent.json").exists()
