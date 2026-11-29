"""Contrato del launcher y plantilla, sin instalar programaciones."""

import io
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

import pytest
import yaml
from django.core.management import call_command
from django.core.management.base import CommandError


@pytest.mark.django_db(transaction=True)
def test_scheduled_cut_context_and_failure(monkeypatch):
    for name, value in {
        "EMPRESA_ID": "stack-sintetico-38",
        "PATTERNS_COMPANY_REF": "ignorar",
        "PATTERNS_THRESHOLD": "2",
        "PATTERNS_WINDOW_DAYS": "3",
        "PATTERNS_POLICY": "exact-service-v1",
    }.items():
        monkeypatch.setenv(name, value)
    module = ModuleType("recurrence.registration")
    module.register = Mock(return_value={"created": 1, "linked": 2, "closed": 0})
    monkeypatch.setitem(sys.modules, module.__name__, module)
    cut = datetime(2026, 11, 28, 12, tzinfo=UTC)
    stdout = io.StringIO()
    with patch("django.utils.timezone.now", return_value=cut):
        call_command("run_recurrence", stdout=stdout)
    module.register.assert_called_once_with(
        company_ref="stack-sintetico-38",
        threshold=2,
        window_days=3,
        policy="exact-service-v1",
        as_of=cut,
    )
    assert stdout.getvalue().strip() == "created=1 linked=2 closed=0"
    module.register.side_effect = RuntimeError("private-runtime-detail")
    with pytest.raises(CommandError) as error:
        call_command("run_recurrence")
    assert "private-runtime-detail" not in str(error.value)
    module.register.reset_mock()
    monkeypatch.delenv("PATTERNS_THRESHOLD")
    with pytest.raises(CommandError):
        call_command("run_recurrence")
    module.register.assert_not_called()


def test_template_is_suspended_and_has_no_frequency_or_secret_values():
    path = Path(__file__).resolve().parents[1] / "deploy/recurrence-cronjob.yaml.template"
    job = yaml.safe_load(path.read_text())
    assert job["spec"]["suspend"] is True
    assert job["spec"]["schedule"] == "${PATTERNS_CRON_SCHEDULE}"
    assert job["spec"]["concurrencyPolicy"] == "Forbid"
    pod = job["spec"]["jobTemplate"]["spec"]["template"]["spec"]
    assert pod["automountServiceAccountToken"] is False
    container = pod["containers"][0]
    assert container["command"] == ["python", "manage.py", "run_recurrence"]
    assert "env" not in container
    assert container["envFrom"][1]["secretRef"]["name"] == "${PATTERNS_JOB_SECRET}"


def test_missing_registration_dependency_fails_closed(monkeypatch):
    monkeypatch.setitem(sys.modules, "recurrence.registration", None)
    with pytest.raises(CommandError, match="details suppressed"):
        call_command("run_recurrence")
