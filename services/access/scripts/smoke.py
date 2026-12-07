"""Smoke del despliegue de Accesos. Solo biblioteca estándar. Sale con 0 si todo está bien.

Variables: ACCESS_URL (default http://127.0.0.1:8002), SMOKE_TIMEOUT (segundos, default 60),
SMOKE_CORREO y SMOKE_PASSWORD (opcionales: si están, se comprueba un inicio de sesión real).

Lo que importa de este smoke es que **falla si el login deja de responder**, que es el
criterio del #192. Para eso no hace falta una cuenta: un intento con credenciales que no
existen tiene que contestar 401 con `credenciales_invalidas`. Si contesta 404, 500 o nada,
el camino del login está roto aunque `/health/ready` siga diciendo que sí.

El correo que se usa para ese intento no existe a propósito, así que no se le suman
intentos fallidos a nadie ni se bloquea ninguna cuenta real.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid

BASE = os.environ.get("ACCESS_URL", "http://127.0.0.1:8002").rstrip("/")
API = f"{BASE}/api/access/v1"
TIMEOUT = float(os.environ.get("SMOKE_TIMEOUT", "60"))
CORREO = os.environ.get("SMOKE_CORREO", "")
PASSWORD = os.environ.get("SMOKE_PASSWORD", "")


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
        crudo = exc.read().decode()[:300]
        try:
            return exc.code, json.loads(crudo or "{}")
        except json.JSONDecodeError:
            return exc.code, {"error": crudo}


def fail(msg):
    print(f"SMOKE FALLÓ: {msg}")
    sys.exit(1)


def ok(msg):
    print(f"ok  {msg}")


def esperar_a_que_responda():
    limite = time.monotonic() + TIMEOUT
    while True:
        try:
            codigo, cuerpo = call("GET", f"{BASE}/health/ready")
        except OSError as exc:
            codigo, cuerpo = 0, {"error": str(exc)}
        if codigo == 200:
            ok("/health/ready")
            return
        if time.monotonic() > limite:
            fail(f"/health/ready no respondió 200 en {TIMEOUT:.0f}s ({codigo} {cuerpo})")
        time.sleep(2)


def revisar_jwks():
    codigo, cuerpo = call("GET", f"{API}/.well-known/jwks.json")
    if codigo != 200:
        fail(f"el JWKS respondió {codigo}")
    claves = cuerpo.get("keys") or []
    if not claves:
        fail("el JWKS no trae ninguna clave; los demás servicios no pueden validar tokens")
    primera = claves[0]
    if primera.get("alg") != "RS256" or not primera.get("kid"):
        fail(f"la clave del JWKS no es RS256 con kid: {primera}")
    ok(f"JWKS con {len(claves)} clave(s) RS256")


def revisar_que_el_login_responde():
    """El corazón del smoke: el login tiene que contestar, y contestar lo que dice el contrato."""
    inexistente = f"smoke-{uuid.uuid4().hex[:12]}@example.invalid"
    codigo, cuerpo = call(
        "POST", f"{API}/login", {"correo": inexistente, "password": "credencial-de-smoke"}
    )
    if codigo != 401:
        fail(f"el login respondió {codigo} en vez de 401 con credenciales que no existen: {cuerpo}")
    if cuerpo.get("codigo") != "credenciales_invalidas":
        fail(f"el login respondió 401 pero con el código equivocado: {cuerpo}")
    ok("login responde 401 credenciales_invalidas")


def revisar_que_las_rutas_protegidas_piden_token():
    codigo, cuerpo = call("GET", f"{API}/roles")
    if codigo != 401:
        fail(f"/roles respondió {codigo} sin token; debía ser 401")
    if cuerpo.get("codigo") != "no_autenticado":
        fail(f"/roles respondió 401 pero con el código equivocado: {cuerpo}")
    ok("las rutas protegidas piden token")


def revisar_login_real():
    """Solo si el pipeline trae credenciales. Comprueba la sesión de punta a punta."""
    codigo, cuerpo = call("POST", f"{API}/login", {"correo": CORREO, "password": PASSWORD})
    if codigo != 200:
        fail(f"el login con credenciales buenas respondió {codigo}: {cuerpo}")
    faltantes = [c for c in ("acceso", "refresco", "token_tipo", "expira_en") if c not in cuerpo]
    if faltantes:
        fail(f"la respuesta del login no trae {faltantes}; el contrato va en español")
    codigo, yo = call("GET", f"{API}/me", token=cuerpo["acceso"])
    if codigo != 200:
        fail(f"/me respondió {codigo} con el token recién emitido: {yo}")
    ok(f"inicio de sesión real y /me para {CORREO}")


def main():
    print(f"Smoke de Accesos contra {BASE}")
    esperar_a_que_responda()
    revisar_jwks()
    revisar_que_el_login_responde()
    revisar_que_las_rutas_protegidas_piden_token()
    if CORREO and PASSWORD:
        revisar_login_real()
    else:
        print("--  sin SMOKE_CORREO/SMOKE_PASSWORD: se omite el inicio de sesión real")
    print("SMOKE OK")


if __name__ == "__main__":
    main()
