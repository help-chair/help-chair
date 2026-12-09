import pytest
from django.db import IntegrityError
from django.db import connection as db_connection
from django.utils import timezone
from rest_framework.test import APIClient

from events.models import (
    BusinessService,
    ChangeType,
    Event,
    EventHistory,
    EventType,
    Impact,
    PriorityMatrix,
    RecurrencePolicy,
    SlaPolicy,
    Urgency,
)
from events.priority_defaults import DEFAULT_MATRIX
from events.serializers.configuration import BusinessServiceConfigSerializer
from tests.factories import make_event

pytestmark = pytest.mark.django_db


def _client(jwt_tokens, *, role="administrador", permissions=("empresa:configurar",)):
    client = APIClient()
    client.credentials(
        HTTP_AUTHORIZATION=f"Bearer {jwt_tokens(role=role, permissions=permissions)}"
    )
    return client


def _service_payload(**overrides):
    return {
        "code": "payments",
        "name": "Payments",
        "importance": "HIGH",
        **overrides,
    }


def _register_event(api, *, title, impact="HIGH", urgency="HIGH"):
    return api.post(
        "/api/v1/events",
        {
            "origin": "SYSTEM",
            "title": title,
            "message": "Configuration API test event",
            "impact": impact,
            "urgency": urgency,
        },
        format="json",
    )


def test_services_crud_and_immutable_code(jwt_tokens):
    api = _client(jwt_tokens)
    created = api.post("/api/v1/services", _service_payload(), format="json")
    assert created.status_code == 201
    assert created.json()["code"] == "payments"
    assert created.json()["is_active"] is True
    assert created["Location"].endswith(f"/{created.json()['id']}")

    detail_url = f"/api/v1/services/{created.json()['id']}"
    assert api.get(detail_url).status_code == 200
    page = api.get("/api/v1/services").json()
    assert page["count"] == 1
    assert page["results"][0]["id"] == created.json()["id"]

    duplicate = api.post("/api/v1/services", _service_payload(name="Duplicate"), format="json")
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "duplicate_code"

    invalid = api.post("/api/v1/services", _service_payload(importance="URGENT"), format="json")
    assert invalid.status_code == 422
    assert invalid.json()["code"] == "validation_error"

    changed_code = api.patch(detail_url, {"code": "renamed"}, format="json")
    assert changed_code.status_code == 422
    changed_code_put = api.put(
        detail_url,
        {"code": "renamed", "name": "Payments", "importance": "HIGH", "is_active": True},
        format="json",
    )
    assert changed_code_put.status_code == 422
    same_code = api.put(
        detail_url,
        {"code": "payments", "name": "Payments v2", "importance": "MEDIUM", "is_active": True},
        format="json",
    )
    assert same_code.status_code == 200
    assert same_code.json()["code"] == "payments"
    assert same_code.json()["name"] == "Payments v2"

    omitted_code = api.put(
        detail_url,
        {"name": "Payments v3", "importance": "LOW", "is_active": False},
        format="json",
    )
    assert omitted_code.status_code == 200
    assert omitted_code.json()["code"] == "payments"
    assert omitted_code.json()["is_active"] is False

    assert api.delete(detail_url).status_code == 204
    assert api.get(detail_url).status_code == 404


@pytest.mark.parametrize("dependency", ["event", "sla", "recurrence"])
def test_service_delete_conflicts_when_in_use(jwt_tokens, dependency):
    service = BusinessService.objects.create(
        code=f"used-{dependency}", name="Used", importance="HIGH"
    )
    if dependency == "event":
        make_event(service=service)
    elif dependency == "sla":
        SlaPolicy.objects.create(
            service=service, priority="P2", response_minutes=30, resolution_minutes=120
        )
    else:
        RecurrencePolicy.objects.create(
            service=service,
            event_type=EventType.WARNING,
            threshold_count=2,
            window_days=7,
        )

    response = _client(jwt_tokens).delete(f"/api/v1/services/{service.pk}")
    assert response.status_code == 409
    assert response.json()["code"] == "service_in_use"
    assert BusinessService.objects.filter(pk=service.pk).exists()


def test_service_permissions_and_authenticated_read(jwt_tokens):
    anonymous = APIClient()
    assert anonymous.get("/api/v1/services").status_code == 401

    invalid = APIClient()
    invalid.credentials(
        HTTP_AUTHORIZATION=f"Bearer {jwt_tokens(signing_key=jwt_tokens.invalid_private_key)}"
    )
    assert invalid.get("/api/v1/services").status_code == 401

    no_token_write = anonymous.post("/api/v1/services", _service_payload(), format="json")
    assert no_token_write.status_code == 401

    agent = _client(jwt_tokens, role="agente_n1", permissions=("tickets:atender",))
    assert agent.get("/api/v1/services").status_code == 200
    forbidden = agent.post("/api/v1/services", _service_payload(), format="json")
    assert forbidden.status_code == 403
    assert forbidden.json()["code"] == "permission_denied"

    admin = _client(jwt_tokens)
    assert admin.post("/api/v1/services", _service_payload(), format="json").status_code == 201


def test_priority_matrix_initializes_nine_defaults_and_preserves_changes(jwt_tokens):
    api = _client(jwt_tokens, role="usuario_final", permissions=("tickets:ver",))
    first = api.get("/api/v1/priority-matrix")
    assert first.status_code == 200
    assert len(first.json()["items"]) == 9
    assert [(cell["impact"], cell["urgency"]) for cell in first.json()["items"]] == [
        (impact, urgency) for impact in Impact.values for urgency in Urgency.values
    ]
    assert {
        (cell["impact"], cell["urgency"]): cell["priority"] for cell in first.json()["items"]
    } == DEFAULT_MATRIX
    assert PriorityMatrix.objects.count() == 9

    PriorityMatrix.objects.filter(impact=Impact.HIGH, urgency=Urgency.HIGH).update(priority="P4")
    preserved = api.get("/api/v1/priority-matrix")
    assert preserved.json()["items"][0]["priority"] == "P4"

    updated = _client(jwt_tokens).put(
        "/api/v1/priority-matrix/LOW/LOW", {"priority": "P2"}, format="json"
    )
    assert updated.status_code == 200
    assert updated.json() == {"impact": "LOW", "urgency": "LOW", "priority": "P2"}
    assert api.get("/api/v1/priority-matrix").json()["items"][-1]["priority"] == "P2"


@pytest.mark.parametrize(
    "path,body",
    [
        ("/api/v1/priority-matrix/INVALID/LOW", {"priority": "P1"}),
        ("/api/v1/priority-matrix/LOW/INVALID", {"priority": "P1"}),
        ("/api/v1/priority-matrix/LOW/LOW", {"priority": "P9"}),
    ],
)
def test_priority_matrix_rejects_invalid_values(jwt_tokens, path, body):
    response = _client(jwt_tokens).put(path, body, format="json")
    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"


def test_priority_matrix_update_requires_company_configuration(jwt_tokens):
    api = _client(jwt_tokens, role="agente_n1", permissions=("tickets:atender",))
    response = api.put("/api/v1/priority-matrix/LOW/LOW", {"priority": "P2"}, format="json")
    assert response.status_code == 403


def test_matrix_change_does_not_change_existing_event_but_affects_new_events(jwt_tokens):
    from django.core.management import call_command

    call_command("seed_priority")
    first = _register_event(
        APIClient(),
        title="Priority matrix snapshot",
        impact="HIGH",
        urgency="HIGH",
    )
    assert first.status_code == 201
    event_id = first.json()["id"]

    admin = _client(jwt_tokens)
    changed = admin.put("/api/v1/priority-matrix/HIGH/HIGH", {"priority": "P4"}, format="json")
    assert changed.status_code == 200

    repeated = _register_event(
        APIClient(),
        title="Priority matrix snapshot",
        impact="HIGH",
        urgency="HIGH",
    )
    assert repeated.status_code == 200
    assert repeated.json()["id"] == event_id
    assert repeated.json()["priority"] == "P1"

    new_event = _register_event(
        APIClient(),
        title="Priority matrix after change",
        impact="HIGH",
        urgency="HIGH",
    )
    assert new_event.status_code == 201
    assert new_event.json()["priority"] == "P4"


def test_occurrences_recalculate_modifiers_from_saved_base_priority():
    from django.core.management import call_command

    call_command("seed_priority")
    from events.models import PriorityModifier

    PriorityModifier.objects.filter(code="recurrencia-10").update(condition_value="2")
    client = APIClient()
    first = _register_event(
        client, title="Saved base recurrence", impact="MEDIUM", urgency="MEDIUM"
    )
    assert first.status_code == 201
    event = Event.objects.get(pk=first.json()["id"])
    assert event.base_priority == "P3"

    PriorityMatrix.objects.filter(impact="MEDIUM", urgency="MEDIUM").update(priority="P4")
    repeated = _register_event(
        client, title="Saved base recurrence", impact="MEDIUM", urgency="MEDIUM"
    )
    assert repeated.status_code == 200
    assert repeated.json()["priority"] == "P2"
    event.refresh_from_db()
    assert event.base_priority == "P3"


def test_legacy_event_without_base_priority_keeps_its_priority_on_occurrence():
    from django.core.management import call_command

    call_command("seed_priority")
    from events.models import PriorityModifier

    PriorityModifier.objects.filter(code="recurrencia-10").update(condition_value="2")
    client = APIClient()
    first = _register_event(
        client, title="Legacy event without base", impact="MEDIUM", urgency="MEDIUM"
    )
    event = Event.objects.get(pk=first.json()["id"])
    Event.objects.filter(pk=event.pk).update(base_priority=None, priority="P3")

    repeated = _register_event(
        client, title="Legacy event without base", impact="MEDIUM", urgency="MEDIUM"
    )
    assert repeated.status_code == 200
    assert repeated.json()["priority"] == "P3"


def test_manual_impact_change_refreshes_base_but_category_change_does_not(monkeypatch):
    from events.models import EventCategory, ModifierField, PriorityModifier
    from events.services.updates import reclassify_event

    PriorityMatrix.objects.create(impact="HIGH", urgency="HIGH", priority="P2")
    event = make_event(
        impact="LOW",
        urgency="LOW",
        priority="P4",
        base_priority="P4",
    )
    event = reclassify_event(event, impact="HIGH", urgency="HIGH")
    assert event.base_priority == "P2"
    assert event.priority == "P2"

    PriorityModifier.objects.create(
        code="security-category",
        condition_field=ModifierField.EVENT_CATEGORY,
        condition_value=EventCategory.SECURITY,
        levels_delta=1,
    )

    def matrix_must_not_be_queried(*args, **kwargs):
        raise AssertionError("A category-only change must use the saved base priority.")

    monkeypatch.setattr("events.services.updates.resolve_priority", matrix_must_not_be_queried)
    event = reclassify_event(event, category=EventCategory.SECURITY)
    assert event.base_priority == "P2"
    assert event.priority == "P1"


def test_base_priority_migration_uses_registration_metadata_deterministically():
    from importlib import import_module

    migration = import_module("events.migrations.0010_event_base_priority")
    event = make_event(priority="P2")
    EventHistory.objects.create(
        event=event,
        change_type=ChangeType.SYSTEM,
        actor_type="SYSTEM",
        description="Evento registrado",
        changed_at=timezone.now(),
        metadata={"priority": {"base": "P3"}},
    )
    EventHistory.objects.create(
        event=event,
        change_type=ChangeType.SYSTEM,
        actor_type="SYSTEM",
        description="Evento registrado",
        changed_at=timezone.now(),
        metadata={"priority": {"base": "P1"}},
    )
    legacy = make_event(priority="P4")
    EventHistory.objects.create(
        event=legacy,
        change_type=ChangeType.SYSTEM,
        actor_type="SYSTEM",
        description="Evento registrado",
        metadata={},
    )

    class Apps:
        def get_model(self, app_label, model_name):
            return {"event": Event, "eventhistory": EventHistory}[model_name.lower()]

    class SchemaEditor:
        connection = db_connection

    migration.backfill_base_priority(Apps(), SchemaEditor())
    event.refresh_from_db()
    legacy.refresh_from_db()
    assert event.base_priority == "P3"
    assert legacy.base_priority is None


def test_duplicate_code_integrity_error_is_translated(monkeypatch, jwt_tokens):
    api = _client(jwt_tokens)
    code = "race-code"

    def save_with_concurrent_insert(serializer, **kwargs):
        raise IntegrityError("UNIQUE constraint failed: business_service.code")

    monkeypatch.setattr(BusinessServiceConfigSerializer, "save", save_with_concurrent_insert)
    response = api.post("/api/v1/services", _service_payload(code=code), format="json")
    assert response.status_code == 409
    assert response.json()["code"] == "duplicate_code"
