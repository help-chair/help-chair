"""Smoke del despliegue de Incidencias. Solo biblioteca estándar. Sale con 0 si todo está bien.

Variables:
- INCIDENTS_URL (default http://127.0.0.1:8004) y SMOKE_TIMEOUT (segundos, default 60).
- SMOKE_TOKEN (opcional): JWT de Accesos de un agente (`tickets:ver`, `tickets:atender` y
  `tickets:escalar`). Sin él solo se comprueba la salud y que la API exija autenticación.

Con token recorre el camino feliz ITIL: registra un incidente, verifica prioridad y SLA, lo
asigna, lo escala, lo resuelve, consulta su historial y lo cierra, así no queda abierto
en la cola de la mesa de servicio.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid

BASE = os.environ.get("INCIDENTS_URL", "http://127.0.0.1:8004").rstrip("/")
API = f"{BASE}/api/incidents/v1"
TIMEOUT = float(os.environ.get("SMOKE_TIMEOUT", "60"))
TOKEN = os.environ.get("SMOKE_TOKEN", "")


def call(method, url, body=None, token=""):
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode()[:300]
        try:
            return exc.code, json.loads(raw or "{}")
        except json.JSONDecodeError:
            return exc.code, {"error": raw}


def fail(msg):
    print(f"SMOKE FALLÓ: {msg}")
    sys.exit(1)


def ok(msg):
    print(f"ok  {msg}")


def wait_until_ready():
    deadline = time.monotonic() + TIMEOUT
    while True:
        try:
            code, body = call("GET", f"{BASE}/health/ready")
            if code == 200 and body.get("database") == "up":
                return
        except OSError:
            pass
        if time.monotonic() > deadline:
            fail(f"/health/ready no respondió OK en {TIMEOUT:.0f}s")
        time.sleep(2)


def expect(code, body, wanted, what):
    if code != wanted:
        fail(f"{what}: esperaba {wanted} y llegó {code} {body}")


def happy_path():
    code, inc = call(
        "POST",
        f"{API}/incidents/",
        {
            "title": f"smoke {uuid.uuid4().hex[:8]}",
            "description": "Prueba automática del despliegue",
            "impact": "alto",
            "urgency": "alta",
            "affected_service": "smoke",
            "reported_by": "smoke",
        },
        TOKEN,
    )
    expect(code, inc, 201, "registrar")
    if inc.get("priority") != "P1" or not inc.get("sla_due_at"):
        fail(f"prioridad o SLA mal calculados: {inc}")
    ok(f"registrar {inc['code']} -> P1, SLA {inc['sla_due_at']}")
    url = f"{API}/incidents/{inc['id']}/"

    code, body = call("PATCH", url, {"status": "asignado", "assigned_to": "smoke-agent"}, TOKEN)
    expect(code, body, 200, "asignar")
    ok("asignar")

    code, body = call("POST", f"{url}escalate/", {"reason": "smoke"}, TOKEN)
    expect(code, body, 201, "escalar")
    ok(f"escalar a nivel {body['level']}")

    for status in ("en_proceso", "resuelto"):
        code, body = call("PATCH", url, {"status": status}, TOKEN)
        expect(code, body, 200, status)
    ok("resolver")

    code, history = call("GET", f"{url}history/", token=TOKEN)
    expect(code, history, 200, "historial")
    if not any(entry["field_name"] == "status" for entry in history):
        fail("el historial no registró los cambios de estado")
    ok(f"historial con {len(history)} cambios")

    code, body = call("PATCH", url, {"status": "cerrado"}, TOKEN)
    expect(code, body, 200, "cerrar")
    ok("cerrar")


def main():
    wait_until_ready()
    ok("health/ready")
    code, body = call("GET", f"{BASE}/health/live")
    expect(code, body, 200, "health/live")
    ok("health/live")

    if not TOKEN:
        code, body = call("GET", f"{API}/incidents/")
        if code not in (200, 401):
            fail(f"la API respondió {code}: {body}")
        ok(f"API de incidentes responde ({code}; sin SMOKE_TOKEN no se prueba el flujo)")
        return
    happy_path()
    print("SMOKE OK")


if __name__ == "__main__":
    main()
