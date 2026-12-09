"""Smoke del despliegue de Eventos. Solo biblioteca estándar. Sale con 0 si todo está bien.

Variables: EVENTS_URL (default http://127.0.0.1:8001), SMOKE_TOKEN (JWT opcional),
SMOKE_TIMEOUT (segundos, default 60).
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid

BASE = os.environ.get("EVENTS_URL", "http://127.0.0.1:8001").rstrip("/")
TOKEN = os.environ.get("SMOKE_TOKEN", "")
TIMEOUT = float(os.environ.get("SMOKE_TIMEOUT", "60"))

# Sin dígitos ni a-f: la huella de deduplicación enmascara los hexadecimales de 8+ caracteres,
# y dos títulos "distintos" se fusionarían en un solo evento.
_LETTERS = str.maketrans("0123456789abcdef", "ghijklmnopqrstuv")


def unique_tag() -> str:
    return uuid.uuid4().hex[:12].translate(_LETTERS)


def call(method, path, body=None):
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, {"error": exc.read().decode()[:200]}


def fail(msg):
    print(f"SMOKE FALLÓ: {msg}")
    sys.exit(1)


def main():
    deadline = time.monotonic() + TIMEOUT
    while True:  # el despliegue puede tardar unos segundos en quedar listo
        try:
            code, body = call("GET", "/health/ready")
        except OSError as exc:
            code, body = 0, {"error": str(exc)}
        if code == 200:
            break
        if time.monotonic() > deadline:
            fail(f"/health/ready no respondió 200 en {TIMEOUT:.0f}s ({code} {body})")
        time.sleep(2)
    print("ok  /health/ready")

    key = f"smoke-{uuid.uuid4()}"
    code, event = call(
        "POST",
        "/api/v1/events",
        {
            "origin": "SYSTEM",
            "event_type": "INFORMATION",
            "action_required": False,
            "title": f"Smoke {key}",
            "message": "Verificación de despliegue",
            "ingestion_key": key,
        },
    )
    if code not in (200, 201):
        fail(f"POST /api/v1/events devolvió {code}: {event}")
    print(f"ok  evento registrado ({event['id']})")

    code, detail = call("GET", f"/api/v1/events/{event['id']}")
    if (
        code != 200
        or detail.get("state") != "CLOSED"
        or detail.get("closure_code") != "AUTO_LOGGED"
    ):
        fail(
            f"la regla 1 no cerró el evento: {code} "
            f"{detail.get('state')} {detail.get('closure_code')}"
        )
    print("ok  regla 1: cerrado como AUTO_LOGGED")

    # El envío en modo deferred depende del worker: un evento de falla debe intentarse.
    code, ev = call(
        "POST",
        "/api/v1/events",
        {
            "origin": "SYSTEM",
            "event_type": "EXCEPTION",
            "category": "FAILURE",
            "title": f"Smoke falla {unique_tag()}",
            "message": "verificación de enrutamiento",
        },
    )
    if code != 201:  # 200 significaría que se fusionó con un evento anterior
        fail(f"POST de falla devolvió {code} (se esperaba 201): {ev}")

    end = time.monotonic() + TIMEOUT
    while True:
        _, d = call("GET", f"/api/v1/events/{ev['id']}")
        routing = d.get("routing", [])
        if routing and (routing[0]["status"] != "PENDING" or routing[0]["attempts"] >= 1):
            break
        if time.monotonic() > end:
            fail(f"el worker no intentó la entrega en {TIMEOUT:.0f}s: {routing}")
        time.sleep(2)
    print(f"ok  regla 6: envío {routing[0]['status']} a {routing[0]['destination']}")
    print("SMOKE OK")


if __name__ == "__main__":
    main()
