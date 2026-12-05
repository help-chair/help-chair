"""Retención de ocurrencias: validación del setting, límite de window_days en la API de políticas
de recurrencia y negativa de set_occurrence_retention cuando una política activa la supera."""

from io import StringIO

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.management import CommandError, call_command
from django.db import connection
from django.test import override_settings
from rest_framework.test import APIClient

from config.settings import validate_occurrence_retention
from events.management.commands.set_occurrence_retention import conflicting_policies
from events.models import RecurrenceAction, RecurrencePolicy

pytestmark = pytest.mark.django_db

REC = "/api/v1/recurrence-policies"


@pytest.fixture
def admin(jwt_tokens):
    client = APIClient()
    token = jwt_tokens(role="administrador", permissions=("empresa:configurar",))
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


def rec_body(**overrides):
    return {"threshold_count": 3, "window_days": 7, "action": "CREATE_PROBLEM", **overrides}


def make_policy(**overrides):
    data = {
        "event_type": "WARNING",
        "category": "",
        "threshold_count": 3,
        "window_days": 7,
        "action": RecurrenceAction.CREATE_PROBLEM,
        "is_active": True,
        **overrides,
    }
    return RecurrencePolicy.objects.create(**data)


# --- Setting ----------------------------------------------------------------------------
@pytest.mark.parametrize("retention, window", [(90, 7), (7, 7), (0, 365)])
def test_valid_retention_settings(retention, window):
    validate_occurrence_retention(retention, window)


@pytest.mark.parametrize(
    "retention, window, message",
    [
        (-1, 7, "EVENT_OCCURRENCE_RETENTION_DAYS"),
        (5, 7, "EVENT_WINDOW_DAYS_DEFAULT"),
    ],
)
def test_invalid_retention_settings(retention, window, message):
    with pytest.raises(ImproperlyConfigured, match=message):
        validate_occurrence_retention(retention, window)


# --- API de políticas de recurrencia ----------------------------------------------------
@override_settings(EVENT_OCCURRENCE_RETENTION_DAYS=30)
def test_create_rejects_a_window_longer_than_the_retention(admin):
    response = admin.post(REC, rec_body(window_days=31), format="json")
    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"
    assert "30 días" in response.json()["fields"]["window_days"]

    assert admin.post(REC, rec_body(window_days=30), format="json").status_code == 201


@override_settings(EVENT_OCCURRENCE_RETENTION_DAYS=0)
def test_without_retention_any_window_is_accepted(admin):
    assert admin.post(REC, rec_body(window_days=365), format="json").status_code == 201


@override_settings(EVENT_OCCURRENCE_RETENTION_DAYS=30)
def test_patch_rejects_a_window_longer_than_the_retention(admin):
    url = f"{REC}/{admin.post(REC, rec_body(), format='json').json()['id']}"
    response = admin.patch(url, {"window_days": 31}, format="json")
    assert response.status_code == 422
    assert "window_days" in response.json()["fields"]
    assert admin.patch(url, {"window_days": 30}, format="json").status_code == 200


def test_reactivating_a_policy_checks_its_window(admin):
    policy = make_policy(window_days=10, is_active=False)
    url = f"{REC}/{policy.id}"
    with override_settings(EVENT_OCCURRENCE_RETENTION_DAYS=8):
        assert admin.patch(url, {"threshold_count": 4}, format="json").status_code == 200
        assert admin.patch(url, {"is_active": True}, format="json").status_code == 422
        reactivated = admin.patch(url, {"is_active": True, "window_days": 8}, format="json")
        assert reactivated.status_code == 200


# --- set_occurrence_retention -----------------------------------------------------------
def test_conflicts_only_count_active_policies_with_a_longer_window():
    longer = make_policy(window_days=10)
    make_policy(event_type="EXCEPTION", window_days=5)
    make_policy(event_type="INFORMATION", window_days=30, is_active=False)

    assert list(conflicting_policies(7)) == [longer]
    assert not conflicting_policies(0).exists()


@override_settings(EVENT_OCCURRENCE_RETENTION_DAYS=5)
def test_command_refuses_a_retention_shorter_than_an_active_policy():
    policy = make_policy(window_days=7)
    with pytest.raises(CommandError, match=f"#{policy.id}"):
        call_command("set_occurrence_retention", stdout=StringIO())


@pytest.mark.skipif(connection.vendor == "postgresql", reason="en PostgreSQL sí se aplica")
def test_command_requires_postgresql():
    with pytest.raises(CommandError, match="PostgreSQL"):
        call_command("set_occurrence_retention", stdout=StringIO())
