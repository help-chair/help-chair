"""Fuentes de eventos (/sources) y la ingesta por webhook con la cabecera X-API-Key."""

import hashlib

import pytest
from rest_framework.test import APIClient

from events.models import Event, EventHistory, EventSource
from events.services.sources import source_for_api_key
from tests.factories import make_event

pytestmark = pytest.mark.django_db

SOURCES = "/api/v1/sources"
EVENTS = "/api/v1/events"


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
def webhook(admin):
    response = admin.post(SOURCES, {"name": "Monitoreo", "kind": "WEBHOOK"}, format="json")
    assert response.status_code == 201
    return response.json()


def _system_event(**overrides):
    return {"origin": "SYSTEM", "title": "Disco lleno", "message": "Sin espacio", **overrides}


def _ingest(api_key, body=None):
    client = APIClient()
    return client.post(EVENTS, body or _system_event(), format="json", HTTP_X_API_KEY=api_key)


# --- CRUD -------------------------------------------------------------------------------
@pytest.mark.parametrize("kind", ["WEBHOOK", "SERVICE"])
def test_keyed_source_gets_its_api_key_only_once(admin, kind):
    response = admin.post(SOURCES, {"name": f"Fuente {kind}", "kind": kind}, format="json")

    assert response.status_code == 201
    body = response.json()
    assert body["api_key"].startswith("hcev_")
    assert len(body["api_key"]) == len("hcev_") + 43
    stored = EventSource.objects.get(pk=body["id"])
    assert stored.api_key_hash == hashlib.sha256(body["api_key"].encode()).hexdigest()
    assert body["api_key"] not in str(EventSource.objects.values().get(pk=body["id"]))

    detail = admin.get(f"{SOURCES}/{body['id']}").json()
    listing = admin.get(SOURCES).json()
    assert "api_key" not in detail
    assert all("api_key" not in item for item in listing)


@pytest.mark.parametrize("kind", ["USER_FORM", "INTERNAL"])
def test_sources_without_api_key(admin, kind):
    response = admin.post(SOURCES, {"name": f"Fuente {kind}", "kind": kind}, format="json")

    assert response.status_code == 201
    assert response.json()["api_key"] is None
    assert EventSource.objects.get(pk=response.json()["id"]).api_key_hash == ""


def test_list_is_ordered_by_name_and_unpaginated(admin, agent):
    for name in ("Zabbix", "Alertas", "Monitoreo"):
        admin.post(SOURCES, {"name": name, "kind": "USER_FORM"}, format="json")

    response = agent.get(SOURCES)

    assert response.status_code == 200
    assert [item["name"] for item in response.json()] == ["Alertas", "Monitoreo", "Zabbix"]


def test_reading_needs_a_jwt_and_writing_needs_empresa_configurar(agent):
    assert APIClient().get(SOURCES).status_code == 401
    assert agent.get(SOURCES).status_code == 200
    denied = agent.post(SOURCES, {"name": "X", "kind": "WEBHOOK"}, format="json")
    assert denied.status_code == 403
    assert not EventSource.objects.exists()


def test_duplicate_name_conflicts_on_create_and_rename(admin, webhook):
    duplicate = admin.post(SOURCES, {"name": "Monitoreo", "kind": "SERVICE"}, format="json")
    other = admin.post(SOURCES, {"name": "Otra", "kind": "USER_FORM"}, format="json").json()
    rename = admin.patch(f"{SOURCES}/{other['id']}", {"name": "Monitoreo"}, format="json")

    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "duplicate_name"
    assert rename.status_code == 409
    assert rename.json()["code"] == "duplicate_name"


def test_patch_changes_name_and_state_but_not_kind(admin, webhook):
    url = f"{SOURCES}/{webhook['id']}"

    renamed = admin.patch(url, {"name": "Monitoreo central", "is_active": False}, format="json")
    kind = admin.patch(url, {"kind": "SERVICE"}, format="json")
    empty = admin.patch(url, {}, format="json")
    put = admin.put(url, {"name": "X", "kind": "WEBHOOK", "is_active": True}, format="json")

    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Monitoreo central"
    assert renamed.json()["is_active"] is False
    assert kind.status_code == 422
    assert "kind" in kind.json()["fields"]
    assert empty.status_code == 422
    assert put.status_code == 405
    assert EventSource.objects.get(pk=webhook["id"]).kind == "WEBHOOK"


def test_delete_without_events_and_conflict_with_events(admin, webhook):
    used = EventSource.objects.create(name="Con eventos", kind="SERVICE")
    make_event(source=used)

    in_use = admin.delete(f"{SOURCES}/{used.pk}")
    deleted = admin.delete(f"{SOURCES}/{webhook['id']}")

    assert in_use.status_code == 409
    assert in_use.json()["code"] == "source_in_use"
    assert deleted.status_code == 204
    assert admin.get(f"{SOURCES}/{webhook['id']}").status_code == 404


def test_unknown_source_is_404(admin):
    assert admin.get(f"{SOURCES}/999").status_code == 404
    assert admin.post(f"{SOURCES}/999/rotate-key").status_code == 404


# --- Rotación ---------------------------------------------------------------------------
def test_rotation_replaces_the_key_immediately(admin, webhook):
    old_key = webhook["api_key"]

    rotated = admin.post(f"{SOURCES}/{webhook['id']}/rotate-key")

    assert rotated.status_code == 200
    new_key = rotated.json()["api_key"]
    assert new_key.startswith("hcev_") and new_key != old_key
    assert _ingest(old_key).status_code == 401
    assert _ingest(new_key).status_code == 201


def test_rotation_gives_a_first_key_to_a_keyed_source_without_one(admin):
    legacy = EventSource.objects.create(name="Plataforma demo", kind="WEBHOOK")

    rotated = admin.post(f"{SOURCES}/{legacy.pk}/rotate-key")

    assert rotated.status_code == 200
    assert source_for_api_key(rotated.json()["api_key"]) == legacy


def test_rotation_conflicts_for_sources_without_api_key(admin, agent):
    form = admin.post(SOURCES, {"name": "Formulario", "kind": "USER_FORM"}, format="json").json()

    conflict = admin.post(f"{SOURCES}/{form['id']}/rotate-key")
    denied = agent.post(f"{SOURCES}/{form['id']}/rotate-key")

    assert conflict.status_code == 409
    assert conflict.json()["code"] == "source_without_api_key"
    assert denied.status_code == 403


# --- Ingesta con X-API-Key ----------------------------------------------------------------
def test_api_key_registers_the_event_with_its_source(webhook):
    response = _ingest(webhook["api_key"])

    assert response.status_code == 201
    assert response.json()["source_name"] == "Monitoreo"
    assert Event.objects.get(pk=response.json()["id"]).source_id == webhook["id"]


def test_api_key_accepts_its_own_source_name(webhook):
    response = _ingest(webhook["api_key"], _system_event(source_name="Monitoreo"))

    assert response.status_code == 201
    assert response.json()["source_name"] == "Monitoreo"


def test_api_key_requires_system_origin_and_a_matching_source_name(admin, webhook):
    admin.post(SOURCES, {"name": "Otra", "kind": "USER_FORM"}, format="json")

    user_origin = _ingest(webhook["api_key"], _system_event(origin="USER"))
    other_source = _ingest(webhook["api_key"], _system_event(source_name="Otra"))

    assert user_origin.status_code == 422
    assert "origin" in user_origin.json()["fields"]
    assert other_source.status_code == 422
    assert "source_name" in other_source.json()["fields"]
    assert not Event.objects.exists()


@pytest.mark.parametrize("api_key", ["", "hcev_inventada", "otra-cosa"])
def test_invalid_api_key_is_401(webhook, api_key):
    response = _ingest(api_key)

    assert response.status_code == 401
    assert response.json()["code"] == "invalid_api_key"
    assert not Event.objects.exists()


def test_inactive_source_blocks_its_key_until_reactivated(admin, webhook):
    url = f"{SOURCES}/{webhook['id']}"
    admin.patch(url, {"is_active": False}, format="json")
    blocked = _ingest(webhook["api_key"])
    admin.patch(url, {"is_active": True}, format="json")
    restored = _ingest(webhook["api_key"])

    assert blocked.status_code == 401
    assert restored.status_code == 201


def test_jwt_and_api_key_together_are_rejected(webhook, jwt_tokens):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {jwt_tokens()}")

    response = client.post(
        EVENTS, _system_event(), format="json", HTTP_X_API_KEY=webhook["api_key"]
    )

    assert response.status_code == 400
    assert response.json()["code"] == "ambiguous_credentials"


def test_keyed_source_cannot_be_named_without_its_key(webhook):
    response = APIClient().post(EVENTS, _system_event(source_name="Monitoreo"), format="json")

    assert response.status_code == 422
    assert "source_name" in response.json()["fields"]


def test_sources_without_key_keep_working_by_name():
    EventSource.objects.create(name="Plataforma demo", kind="WEBHOOK")
    EventSource.objects.create(name="Formulario", kind="USER_FORM")

    for name in ("Plataforma demo", "Formulario"):
        response = APIClient().post(
            EVENTS, _system_event(title=f"Evento {name}", source_name=name), format="json"
        )
        assert response.status_code == 201
        assert response.json()["source_name"] == name


def test_without_header_registration_is_unchanged():
    response = APIClient().post(EVENTS, _system_event(), format="json")

    assert response.status_code == 201
    assert response.json()["source_name"] is None


def test_api_key_records_source_actor_in_history(webhook):
    response = _ingest(webhook["api_key"])

    assert response.status_code == 201
    event_id = response.json()["id"]
    actors = set(EventHistory.objects.filter(event_id=event_id).values_list("actor_ref", flat=True))
    assert f"source:{webhook['id']}" in actors


def test_valid_api_key_updates_last_used_at(webhook):
    source = EventSource.objects.get(pk=webhook["id"])
    assert source.last_used_at is None

    response = _ingest(webhook["api_key"])

    assert response.status_code == 201
    source.refresh_from_db()
    assert source.last_used_at is not None


def test_inactive_source_with_events_blocks_key_and_still_rejects_delete(admin, webhook):
    used_source = EventSource.objects.get(pk=webhook["id"])
    make_event(source=used_source)

    patch_resp = admin.patch(f"{SOURCES}/{webhook['id']}", {"is_active": False}, format="json")
    assert patch_resp.status_code == 200

    ingest_resp = _ingest(webhook["api_key"])
    delete_resp = admin.delete(f"{SOURCES}/{webhook['id']}")

    assert ingest_resp.status_code == 401
    assert ingest_resp.json()["code"] == "invalid_api_key"
    assert delete_resp.status_code == 409
    assert delete_resp.json()["code"] == "source_in_use"
