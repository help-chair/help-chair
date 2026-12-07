import pytest
from rest_framework.test import APIClient

from events.models import BusinessService, PriorityMatrix, RecurrencePolicy, SlaPolicy
from events.services.classification import resolve_recurrence
from tests.factories import make_event

pytestmark = pytest.mark.django_db

SLA = "/api/v1/sla-policies"
REC = "/api/v1/recurrence-policies"


def _client(jwt_tokens, *, role="administrador", permissions=("empresa:configurar",)):
    client = APIClient()
    client.credentials(
        HTTP_AUTHORIZATION=f"Bearer {jwt_tokens(role=role, permissions=permissions)}"
    )
    return client


@pytest.fixture
def admin(jwt_tokens):
    return _client(jwt_tokens)


@pytest.fixture
def agent(jwt_tokens):
    return _client(jwt_tokens, role="agente_n1", permissions=("tickets:atender",))


@pytest.fixture
def service():
    return BusinessService.objects.create(code="pagos", name="Pagos", importance="HIGH")


def sla_body(**overrides):
    return {"priority": "P1", "response_minutes": 15, "resolution_minutes": 120, **overrides}


def rec_body(**overrides):
    return {"threshold_count": 3, "window_days": 7, "action": "CREATE_PROBLEM", **overrides}


# --- SLA --------------------------------------------------------------------------------
def test_sla_crud_general_and_per_service(admin, service):
    general = admin.post(SLA, sla_body(), format="json")
    assert general.status_code == 201
    assert general.json()["service_code"] is None
    assert general.json()["uses_business_hours"] is False
    assert general["Location"].endswith(f"/{general.json()['id']}")

    specific = admin.post(SLA, sla_body(service_code="pagos"), format="json")
    assert specific.status_code == 201  # misma prioridad, otro alcance
    assert specific.json()["service_code"] == "pagos"

    url = f"{SLA}/{specific.json()['id']}"
    assert admin.get(url).status_code == 200
    patched = admin.patch(url, {"response_minutes": 10}, format="json")
    assert patched.status_code == 200 and patched.json()["response_minutes"] == 10
    assert admin.delete(url).status_code == 204
    assert admin.get(url).status_code == 404


def test_sla_is_unique_per_service_and_priority(admin, service):
    assert admin.post(SLA, sla_body(), format="json").status_code == 201
    general_again = admin.post(SLA, sla_body(), format="json")
    assert general_again.status_code == 409
    assert general_again.json()["code"] == "duplicate_policy"

    assert admin.post(SLA, sla_body(service_code="pagos"), format="json").status_code == 201
    assert admin.post(SLA, sla_body(service_code="pagos"), format="json").status_code == 409
    assert admin.post(SLA, sla_body(priority="P2"), format="json").status_code == 201


@pytest.mark.parametrize(
    "body",
    [
        sla_body(response_minutes=0),
        sla_body(resolution_minutes=0),
        sla_body(resolution_minutes=5),  # vence antes que la respuesta (15)
        sla_body(priority="P9"),
        sla_body(service_code="no-existe"),
        sla_body(response_minutes="mucho"),
        {},
    ],
)
def test_sla_validation_errors_use_the_error_format(admin, body):
    response = admin.post(SLA, body, format="json")
    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"
    assert response.json()["fields"]


def test_sla_patch_rules(admin):
    url = f"{SLA}/{admin.post(SLA, sla_body(), format='json').json()['id']}"
    assert admin.patch(url, {"priority": "P2"}, format="json").status_code == 422
    assert admin.patch(url, {"service_code": "pagos"}, format="json").status_code == 422
    assert admin.patch(url, {}, format="json").status_code == 422
    assert admin.patch(url, {"response_minutes": 500}, format="json").status_code == 422
    assert admin.patch(url, {"resolution_minutes": 10}, format="json").status_code == 422
    assert admin.patch(url, {"uses_business_hours": True}, format="json").status_code == 200
    assert admin.patch(f"{SLA}/99999", {"response_minutes": 5}, format="json").status_code == 404


def test_sla_list_is_not_paginated_and_filters(admin, service):
    admin.post(SLA, sla_body(), format="json")
    admin.post(SLA, sla_body(priority="P2"), format="json")
    admin.post(SLA, sla_body(service_code="pagos"), format="json")

    everything = admin.get(SLA).json()
    assert isinstance(everything, list) and len(everything) == 3
    assert len(admin.get(SLA, {"service_code": "default"}).json()) == 2
    assert len(admin.get(SLA, {"service_code": "pagos"}).json()) == 1
    assert admin.get(SLA, {"service_code": "otro"}).json() == []
    assert len(admin.get(SLA, {"priority": "P2"}).json()) == 1
    assert admin.get(SLA, {"priority": "P9"}).status_code == 422


def test_sla_in_use_cannot_be_deleted(admin):
    created = admin.post(SLA, sla_body(), format="json").json()
    make_event(sla_policy=SlaPolicy.objects.get(pk=created["id"]))
    response = admin.delete(f"{SLA}/{created['id']}")
    assert response.status_code == 409
    assert response.json()["code"] == "policy_in_use"
    assert SlaPolicy.objects.filter(pk=created["id"]).exists()


def test_sla_change_only_applies_to_new_events(admin):
    PriorityMatrix.objects.create(impact="HIGH", urgency="HIGH", priority="P1")
    policy_id = admin.post(SLA, sla_body(), format="json").json()["id"]
    public = APIClient()

    def register(title):
        return public.post(
            "/api/v1/events",
            {
                "origin": "SYSTEM",
                "event_type": "EXCEPTION",
                "title": title,
                "message": "timeout",
                "impact": "HIGH",
                "urgency": "HIGH",
            },
            format="json",
        )

    first = register("Pagos caido")
    assert first.status_code == 201
    event_url = f"/api/v1/events/{first.json()['id']}"
    before = public.get(event_url).json()
    assert before["response_due_at"] is not None

    changed = admin.patch(
        f"{SLA}/{policy_id}", {"response_minutes": 5, "resolution_minutes": 30}, format="json"
    )
    assert changed.status_code == 200

    after = public.get(event_url).json()
    assert after["response_due_at"] == before["response_due_at"]
    assert after["resolution_due_at"] == before["resolution_due_at"]

    second = register("Correo caido")
    assert second.status_code == 201
    assert second.json()["response_due_at"] != before["response_due_at"]


# --- Recurrencia ------------------------------------------------------------------------
def test_recurrence_crud(admin):
    created = admin.post(REC, rec_body(), format="json")
    assert created.status_code == 201
    body = created.json()
    assert (body["event_type"], body["category"], body["service_code"]) == (None, None, None)
    assert body["is_active"] is True

    url = f"{REC}/{body['id']}"
    assert admin.get(url).status_code == 200
    patched = admin.patch(url, {"threshold_count": 5, "is_active": False}, format="json")
    assert patched.status_code == 200
    assert (patched.json()["threshold_count"], patched.json()["is_active"]) == (5, False)
    assert isinstance(admin.get(REC).json(), list)
    assert admin.delete(url).status_code == 204
    assert admin.get(url).status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        rec_body(threshold_count=0),
        rec_body(window_days=0),
        rec_body(action="OTRA"),
        rec_body(event_type="CRITICA"),
        rec_body(category="OTRA"),
        rec_body(service_code="no-existe"),
        {"threshold_count": 3, "window_days": 7},  # falta la acción
    ],
)
def test_recurrence_validation_errors(admin, body):
    response = admin.post(REC, body, format="json")
    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"
    assert response.json()["fields"]


@pytest.mark.parametrize("action", ["WATCH_ALERT", "CREATE_PROBLEM"])
def test_recurrence_accepts_both_actions(admin, action):
    assert admin.post(REC, rec_body(action=action), format="json").status_code == 201


def test_recurrence_scope_is_unique(admin, service):
    assert admin.post(REC, rec_body(), format="json").status_code == 201
    again = admin.post(REC, rec_body(threshold_count=9), format="json")
    assert again.status_code == 409 and again.json()["code"] == "duplicate_policy"

    assert admin.post(REC, rec_body(event_type="WARNING"), format="json").status_code == 201
    assert admin.post(REC, rec_body(event_type="WARNING"), format="json").status_code == 409
    assert (
        admin.post(REC, rec_body(event_type="WARNING", service_code="pagos"), format="json")
    ).status_code == 201

    inactive = RecurrencePolicy.objects.get(event_type="WARNING", service__isnull=True)
    inactive.is_active = False
    inactive.save()
    assert admin.post(REC, rec_body(event_type="WARNING"), format="json").status_code == 409


def test_recurrence_patch_rules(admin):
    url = f"{REC}/{admin.post(REC, rec_body(), format='json').json()['id']}"
    for field in ({"event_type": "WARNING"}, {"category": "SECURITY"}, {"service_code": "x"}):
        assert admin.patch(url, field, format="json").status_code == 422
    assert admin.patch(url, {}, format="json").status_code == 422
    assert admin.patch(url, {"window_days": 0}, format="json").status_code == 422
    assert admin.patch(f"{REC}/99999", {"window_days": 2}, format="json").status_code == 404


def test_the_most_specific_policy_wins_after_creating_it_through_the_api(admin, service):
    admin.post(REC, rec_body(event_type="WARNING", threshold_count=5), format="json")
    admin.post(
        REC,
        rec_body(event_type="WARNING", service_code="pagos", threshold_count=2),
        format="json",
    )
    assert resolve_recurrence(make_event(event_type="WARNING")).threshold_count == 5
    assert (
        resolve_recurrence(make_event(event_type="WARNING", service=service)).threshold_count == 2
    )


# --- Permisos ---------------------------------------------------------------------------
@pytest.mark.parametrize("base, body", [(SLA, sla_body()), (REC, rec_body())])
def test_permissions(admin, agent, jwt_tokens, base, body):
    anonymous = APIClient()
    assert anonymous.get(base).status_code == 401
    assert anonymous.post(base, body, format="json").status_code == 401

    created = admin.post(base, body, format="json").json()
    url = f"{base}/{created['id']}"
    for reader in (agent, _client(jwt_tokens, role="usuario_final", permissions=("tickets:ver",))):
        assert reader.get(base).status_code == 200
        assert reader.get(url).status_code == 200

    assert agent.post(base, body, format="json").status_code == 403
    assert agent.patch(url, {"window_days": 2}, format="json").status_code == 403
    assert agent.delete(url).status_code == 403
    assert agent.post(base, body, format="json").json()["code"] == "permission_denied"
