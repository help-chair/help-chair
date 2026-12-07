"""Una prueba de integración por regla (1 a 9) contra `podman compose` (make up).

Uso: make test-e2e   (EVENTS_URL por defecto http://127.0.0.1:8001)

La regla 2 solo se prueba si el stack la tiene activa (Eventos con USE_REAL_KB y KNOWLEDGE_URL)
y la prueba recibe USE_REAL_KB=true, KB_USER_JWT (token de un usuario final de Accesos) y
KB_QUERY (título que coincide con un artículo publicado y visible para ese usuario).
"""

import os
import time
import uuid

import httpx
import pytest

BASE = os.environ.get("EVENTS_URL", "http://127.0.0.1:8001").rstrip("/")
TOKEN = os.environ.get("SMOKE_TOKEN", "")
STRICT = os.environ.get("STRICT_DELIVERY") == "1"
WAIT = float(os.environ.get("E2E_WAIT", "40"))  # el worker entrega cada ~5 s
KB_ACTIVE = os.environ.get("USE_REAL_KB", "").strip().lower() in {"1", "true", "yes"}
KB_USER_JWT = os.environ.get("KB_USER_JWT", "")
KB_QUERY = os.environ.get("KB_QUERY", "")
_HEX_TO_LETTERS = str.maketrans("0123456789abcdef", "ghijklmnopqrstuv")

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not os.environ.get("INTEGRATION"), reason="Usa INTEGRATION=1 y make up"),
]


@pytest.fixture(scope="module")
def api():
    headers = {"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}
    with httpx.Client(base_url=BASE, headers=headers, timeout=10) as client:
        yield client


def uid() -> str:
    # Sin dígitos ni a-f: fingerprint.py enmascara los hex de 8+ caracteres
    # y dos títulos "distintos" darían la misma huella.
    return uuid.uuid4().hex[:12].translate(_HEX_TO_LETTERS)


def post(api, **body):
    body.setdefault("message", "prueba e2e")
    body["title"] = f"{body.pop('title', 'e2e')} {uid()}"
    resp = api.post("/api/v1/events", json=body)
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


def detail(api, event_id):
    resp = api.get(f"/api/v1/events/{event_id}")
    assert resp.status_code == 200, resp.text
    return resp.json()


def wait_routing(api, event_id, destination):
    """Espera a que el envío a `destination` deje de estar PENDING."""
    deadline = time.monotonic() + WAIT
    while True:
        entries = [r for r in detail(api, event_id)["routing"] if r["destination"] == destination]
        if entries and entries[0]["status"] != "PENDING":
            return entries[0]
        if time.monotonic() > deadline:
            pytest.fail(f"Sin resultado de entrega a {destination} en {WAIT:.0f}s: {entries}")
        time.sleep(2)


def assert_delivered(entry, rule):
    assert entry["rule_code"] == rule
    if STRICT:
        assert entry["status"] == "SENT", entry
        assert entry["remote_id"]
    else:  # el destino puede no estar listo: debe quedar SENT o TRIAGE con motivo
        assert entry["status"] in ("SENT", "TRIAGE"), entry
        if entry["status"] == "TRIAGE":
            assert entry["last_error"]


def assert_published_to_requests(api, event_id, rule):
    data = detail(api, event_id)
    assert not [r for r in data["routing"] if r["destination"] == "REQUESTS"]  # sin envío HTTP
    page = api.get(f"/api/v1/events/{event_id}/history").json()
    assert any(e["rule_code"] == rule for e in page["results"]), page["results"]


def test_r1_system_info_auto_closes(api):
    event = post(api, origin="SYSTEM", event_type="INFORMATION", action_required=False)
    data = detail(api, event["id"])
    assert (data["state"], data["closure_code"]) == ("CLOSED", "AUTO_LOGGED")
    assert data["routing"] == []


@pytest.mark.skipif(
    not (KB_ACTIVE and KB_USER_JWT and KB_QUERY),
    reason=(
        "Regla 2 apagada en este stack: requiere Eventos con USE_REAL_KB y KNOWLEDGE_URL, y "
        "USE_REAL_KB=true, KB_USER_JWT y KB_QUERY en la prueba"
    ),
)
def test_r2_user_with_kb_solution(api):
    resp = api.post(
        "/api/v1/events",
        json={
            "origin": "USER",
            "event_type": "EXCEPTION",
            "category": "FAILURE",
            "title": KB_QUERY,
            "message": f"prueba e2e {uid()}",
        },
        headers={"Authorization": f"Bearer {KB_USER_JWT}"},
    )
    assert resp.status_code == 201, resp.text
    kb_response = resp.json().get("kb_response")
    assert kb_response and kb_response["solution"]["title"], resp.json()
    page = api.get(f"/api/v1/events/{resp.json()['id']}/history").json()
    assert any(e["rule_code"] == "R2" for e in page["results"]), page["results"]


def test_r3_warning_below_threshold_monitored_only(api):
    event = post(api, origin="SYSTEM", event_type="WARNING")
    data = detail(api, event["id"])
    assert data["state"] == "NEW" and data["occurrence_count"] == 1
    assert data["routing"] == []


def test_r4_security_reclassified_and_published_to_outbox(api):
    event = post(api, origin="SYSTEM", event_type="EXCEPTION", category="SECURITY")
    assert event["event_type"] == "WARNING"  # la regla 4 reclasifica a advertencia
    data = detail(api, event["id"])
    assert not [r for r in data["routing"] if r["destination"] == "ACCESS"]  # sin envío HTTP
    page = api.get(f"/api/v1/events/{event['id']}/history").json()
    assert any(e["rule_code"] == "R4" for e in page["results"]), page["results"]


def test_r5_catalog_request_routes_to_requests(api):
    event = post(api, origin="USER", event_type="INFORMATION", category="REQUEST")
    assert_published_to_requests(api, event["id"], "R5")


def test_r6_failure_routes_to_incidents(api):
    event = post(
        api,
        origin="SYSTEM",
        event_type="EXCEPTION",
        category="FAILURE",
        impact="HIGH",
        urgency="HIGH",
    )
    entry = wait_routing(api, event["id"], "INCIDENTS")
    assert entry["rule_code"] == "R6"
    assert entry["status"] == "SENT" and entry["remote_id"], entry  # Incidencias sí existe


def test_r7_repeated_pattern_routes_to_problems(api):
    body = {"origin": "SYSTEM", "event_type": "WARNING", "message": "disco al 85 %"}
    title = f"Disco {uid()}"
    last = None
    for _ in range(3):  # umbral por defecto: 3
        resp = api.post("/api/v1/events", json={**body, "title": title})
        assert resp.status_code in (200, 201), resp.text
        last = resp.json()
    assert last["occurrence_count"] == 3
    entry = wait_routing(api, last["id"], "PROBLEMS")
    assert_delivered(entry, "R7")


def test_r8_change_routes_to_requests(api):
    event = post(api, origin="USER", event_type="INFORMATION", category="CHANGE")
    assert_published_to_requests(api, event["id"], "R8")


def test_r9_unmatched_routes_to_incidents_for_manual_triage(api):
    event = post(api, origin="USER", event_type="INFORMATION")
    entry = wait_routing(api, event["id"], "INCIDENTS")
    assert entry["rule_code"] == "R9"
    assert entry["status"] == "SENT" and entry["remote_id"], entry
