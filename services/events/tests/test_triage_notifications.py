from datetime import UTC, datetime, timedelta

import pytest
from rest_framework.test import APIClient

from events.models import EventHistory, EventNotification, EventState, OutboxMessage, SlaPolicy
from tests.factories import make_event

pytestmark = pytest.mark.django_db


def _management_request(client, operation, event, body):
    if operation == "patch":
        return client.patch(f"/api/v1/events/{event.id}", body, format="json")
    return client.post(f"/api/v1/events/{event.id}/transitions", body, format="json")


def _management_body(operation):
    if operation == "patch":
        return {"assigned_to_ref": "agent-7"}
    return {"to_state": "ASSIGNED", "assigned_to_ref": "agent-7"}


def _client(token):
    client = APIClient()
    if token is not None:
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


@pytest.mark.parametrize("operation", ["patch", "transition"])
def test_management_requires_valid_jwt_and_tickets_permission(operation, jwt_tokens):
    SlaPolicy.objects.create(priority="P3", response_minutes=30, resolution_minutes=120)
    event = make_event()
    body = _management_body(operation)

    assert _management_request(_client(None), operation, event, body).status_code == 401

    invalid_tokens = [
        "not-a-jwt",
        jwt_tokens(signing_key=jwt_tokens.invalid_private_key),
        jwt_tokens(expires_in=timedelta(seconds=-1)),
        jwt_tokens(omit_claims=("rol",)),
    ]
    for token in invalid_tokens:
        assert _management_request(_client(token), operation, event, body).status_code == 401

    forbidden = jwt_tokens(permissions=())
    assert _management_request(_client(forbidden), operation, event, body).status_code == 403

    authorized = jwt_tokens(permissions=("tickets:atender",))
    response = _management_request(_client(authorized), operation, event, body)
    assert response.status_code == 200
    assert response.json()["state"] == EventState.ASSIGNED


def test_transition_to_assigned_requires_an_assignee(jwt_tokens):
    event = make_event()
    response = _client(jwt_tokens()).post(
        f"/api/v1/events/{event.id}/transitions",
        {"to_state": "ASSIGNED"},
        format="json",
    )

    assert response.status_code == 422
    event.refresh_from_db()
    assert event.state == EventState.NEW
    assert not event.assigned_to_ref and not event.assigned_group_ref


@pytest.mark.parametrize(
    ("token_permissions", "expected_reporter"),
    [((), "end-user-1"), (("tickets:atender",), None)],
)
def test_post_derives_reporter_from_user_token(jwt_tokens, token_permissions, expected_reporter):
    body = {
        "origin": "USER",
        "title": "Solicitud del usuario",
        "message": "No puedo acceder",
        "reporter_ref": "spoofed-user",
    }
    response = _client(jwt_tokens(subject="end-user-1", permissions=token_permissions)).post(
        "/api/v1/events", body, format="json"
    )

    assert response.status_code == 201
    assert response.json()["reporter_ref"] == expected_reporter


def test_post_is_anonymous_without_header_but_rejects_an_invalid_bearer(jwt_tokens):
    body = {"origin": "USER", "title": "Anónimo", "message": "Reporte"}
    anonymous_response = APIClient().post("/api/v1/events", body, format="json")
    assert anonymous_response.status_code == 201
    assert anonymous_response.json()["reporter_ref"] is None

    invalid_response = _client("invalid").post("/api/v1/events", body, format="json")
    assert invalid_response.status_code == 401


def test_assignment_guarantees_sla_and_creates_one_notification(jwt_tokens):
    policy = SlaPolicy.objects.create(priority="P3", response_minutes=30, resolution_minutes=120)
    first_seen_at = datetime(2020, 1, 1, tzinfo=UTC)
    event = make_event(
        first_seen_at=first_seen_at,
        last_seen_at=first_seen_at,
        reporter_ref="reporter-1",
    )
    client = _client(jwt_tokens())

    response = client.patch(
        f"/api/v1/events/{event.id}",
        {"assigned_to_ref": "agent-7"},
        format="json",
    )

    assert response.status_code == 200
    body = response.json()
    assert body["state"] == EventState.ASSIGNED
    assert body["priority"] == "P3"
    assert body["sla_policy_id"] == policy.id
    assert body["response_due_at"] == "2020-01-01T00:30:00Z"
    assert body["resolution_due_at"] == "2020-01-01T02:00:00Z"
    assert EventNotification.objects.filter(event=event, recipient_ref="reporter-1").count() == 1
    assert (
        OutboxMessage.objects.filter(
            aggregate_id=event.id, message_type="event.state_changed"
        ).count()
        == 1
    )

    detail = client.get(f"/api/v1/events/{event.id}")
    assert detail.status_code == 200
    assert detail.json()["state"] == EventState.ASSIGNED
    assert detail.json()["response_due_at"] == body["response_due_at"]
    assert detail.json()["resolution_due_at"] == body["resolution_due_at"]

    client.patch(
        f"/api/v1/events/{event.id}",
        {"note": "Revisión iniciada"},
        format="json",
    )
    client.patch(
        f"/api/v1/events/{event.id}",
        {"assigned_to_ref": "agent-7"},
        format="json",
    )
    assert EventNotification.objects.filter(event=event).count() == 1

    changed = client.patch(
        f"/api/v1/events/{event.id}",
        {"assigned_to_ref": "agent-8"},
        format="json",
    )
    assert changed.status_code == 200
    assert EventNotification.objects.filter(event=event).count() == 2


@pytest.mark.parametrize("operation", ["patch", "transition"])
def test_assignment_without_sla_policy_fails_atomically(operation, jwt_tokens):
    event = make_event()
    response = _management_request(
        _client(jwt_tokens()),
        operation,
        event,
        _management_body(operation),
    )

    assert response.status_code == 422
    event.refresh_from_db()
    assert event.state == EventState.NEW
    assert event.assigned_to_ref == ""
    assert event.sla_policy_id is None
    assert event.response_due_at is None and event.resolution_due_at is None
    assert not EventHistory.objects.filter(event=event).exists()
    assert not EventNotification.objects.filter(event=event).exists()
    assert not OutboxMessage.objects.filter(aggregate_id=event.id).exists()


@pytest.mark.parametrize(
    "failing_operation", ["create_assignment_notification", "enqueue_state_changed"]
)
def test_notification_or_outbox_failure_rolls_back_assignment(
    failing_operation, monkeypatch, jwt_tokens
):
    SlaPolicy.objects.create(priority="P3", response_minutes=30, resolution_minutes=120)
    event = make_event(reporter_ref="reporter-1")

    def fail(*args, **kwargs):
        raise RuntimeError(f"{failing_operation} failed")

    from events.services import updates

    monkeypatch.setattr(updates, failing_operation, fail)
    client = _client(jwt_tokens())
    client.raise_request_exception = False
    response = client.patch(
        f"/api/v1/events/{event.id}",
        {"assigned_to_ref": "agent-7"},
        format="json",
    )

    assert response.status_code == 500
    event.refresh_from_db()
    assert event.state == EventState.NEW
    assert event.assigned_to_ref == ""
    assert not EventHistory.objects.filter(event=event).exists()
    assert not EventNotification.objects.filter(event=event).exists()
    assert not OutboxMessage.objects.filter(aggregate_id=event.id).exists()


def test_assignment_without_reporter_is_saved_as_audit_notification(jwt_tokens):
    SlaPolicy.objects.create(priority="P3", response_minutes=30, resolution_minutes=120)
    event = make_event()
    response = _client(jwt_tokens()).patch(
        f"/api/v1/events/{event.id}",
        {"assigned_group_ref": "triage"},
        format="json",
    )

    assert response.status_code == 200
    notification = EventNotification.objects.get(event=event)
    assert notification.recipient_ref is None
    assert notification.state == EventState.ASSIGNED


def test_notifications_are_private_and_can_be_marked_read(jwt_tokens):
    SlaPolicy.objects.create(priority="P3", response_minutes=30, resolution_minutes=120)
    agent = _client(jwt_tokens())
    notification_ids = {}
    for reporter in ("reporter-1", "reporter-2"):
        event = make_event(reporter_ref=reporter)
        response = agent.patch(
            f"/api/v1/events/{event.id}",
            {"assigned_to_ref": "agent-7"},
            format="json",
        )
        assert response.status_code == 200
        notification_ids[reporter] = str(EventNotification.objects.get(event=event).id)

    reporter_client = _client(jwt_tokens(subject="reporter-1", permissions=()))
    assert APIClient().get("/api/v1/events/notifications").status_code == 401
    page = reporter_client.get("/api/v1/events/notifications")
    assert page.status_code == 200
    assert [item["id"] for item in page.json()["results"]] == [notification_ids["reporter-1"]]

    own = reporter_client.patch(
        f"/api/v1/events/notifications/{notification_ids['reporter-1']}",
        {"read": True},
        format="json",
    )
    assert own.status_code == 200
    assert own.json()["read_at"] is not None
    assert (
        APIClient()
        .patch(
            f"/api/v1/events/notifications/{notification_ids['reporter-1']}",
            {"read": True},
            format="json",
        )
        .status_code
        == 401
    )

    other = reporter_client.patch(
        f"/api/v1/events/notifications/{notification_ids['reporter-2']}",
        {"read": True},
        format="json",
    )
    assert other.status_code == 404


def test_optional_post_auth_rejects_non_bearer_authorization(jwt_tokens):
    response = APIClient().post(
        "/api/v1/events",
        {"origin": "USER", "title": "Solicitud", "message": "Detalle"},
        format="json",
        HTTP_AUTHORIZATION="Basic abc",
    )

    assert response.status_code == 401
