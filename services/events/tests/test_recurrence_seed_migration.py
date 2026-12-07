"""0015: la política global de advertencias sembrada pasa a CREATE_PROBLEM si nadie la editó."""

import importlib
from datetime import timedelta

import pytest
from django.apps import apps

from events.models import BusinessService, EventType, RecurrenceAction, RecurrencePolicy

pytestmark = pytest.mark.django_db

migration = importlib.import_module("events.migrations.0015_recurrence_seed_create_problem")


def _policy(*, created_by="system", updated_by="", edited_after=None, **scope):
    values = {"event_type": EventType.WARNING, "category": "", "service": None, **scope}
    policy = RecurrencePolicy.objects.create(
        **values,
        threshold_count=3,
        window_days=7,
        action=RecurrenceAction.WATCH_ALERT,
        created_by_ref=created_by,
    )
    updated_at = policy.created_at + (edited_after or timedelta(0))
    RecurrencePolicy.objects.filter(pk=policy.pk).update(
        updated_by_ref=updated_by, updated_at=updated_at
    )
    return policy.pk


def _migrate_and_read(pk):
    migration.seeded_policy_creates_problem(apps, None)
    return RecurrencePolicy.objects.get(pk=pk).action


def test_the_untouched_seeded_policy_creates_problems():
    assert _migrate_and_read(_policy()) == RecurrenceAction.CREATE_PROBLEM


def test_a_policy_restored_by_seed_defaults_reset_creates_problems():
    pk = _policy(updated_by="system", edited_after=timedelta(days=1))

    assert _migrate_and_read(pk) == RecurrenceAction.CREATE_PROBLEM


@pytest.mark.parametrize(
    "edit",
    [
        {"updated_by": "user-1", "edited_after": timedelta(minutes=5)},
        {"updated_by": "", "edited_after": timedelta(hours=1)},
        {"created_by": "user-1"},
    ],
    ids=["editada-por-api", "editada-en-el-admin", "creada-por-la-empresa"],
)
def test_what_the_company_configured_is_kept(edit):
    assert _migrate_and_read(_policy(**edit)) == RecurrenceAction.WATCH_ALERT


def test_scoped_policies_are_kept():
    service = BusinessService.objects.create(code="correo", name="Correo", importance="HIGH")
    by_category = _policy(category="SECURITY")
    by_service = _policy(service=service)

    assert _migrate_and_read(by_category) == RecurrenceAction.WATCH_ALERT
    assert RecurrencePolicy.objects.get(pk=by_service).action == RecurrenceAction.WATCH_ALERT
