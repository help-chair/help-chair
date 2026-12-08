#!/usr/bin/env bash
# Integración y E2E de Eventos sobre un compose efímero: reglas 1–9, KB real, JetStream y smoke.
# Uso: bash services/events/scripts/ci-integration.sh   (lo llama la etapa «Integración y E2E»)
# Requiere uv y Compose (podman compose o docker compose) con los puertos 8001–8006, 5441–5446,
# 4222, 8222, 8025 y 1025 libres. Siembra seed_defaults como Helm, crea un NATS desechable para
# JetStream, deja reportes JUnit y logs en .ci-reports/events/integration/ y siempre borra el stack.
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
SERVICE_DIR="$ROOT/services/events"
COMPOSE_FILE="$ROOT/platform/deploy/local/compose.yaml"
REPORTS="${CI_REPORTS_DIR:-$ROOT/.ci-reports/events/integration}"
READY_TIMEOUT="${CI_READY_TIMEOUT:-600}"
NATS_IMAGE="docker.io/library/nats:2-alpine"
SERVICES=(
  events events-worker events-publisher events-access-consumer events-db
  access access-publisher access-db requests requests-db incidents incidents-db
  problems problems-db knowledge knowledge-db broker mailpit
)
PORTS=(8001 8002 8003 8004 8005 8006 5441 5442 5443 5444 5445 5446 4222 8222 8025 1025)
export PYTHONIOENCODING=utf-8

fail() {
  echo "ERROR: $*" >&2
  exit 1
}

random_hex() {
  od -An -N"$1" -tx1 /dev/urandom | tr -d ' \n'
}

ENGINE="${CI_CONTAINER:-}"
if [ -z "$ENGINE" ]; then
  if command -v podman >/dev/null 2>&1; then ENGINE=podman; else ENGINE=docker; fi
fi
case "$ENGINE" in
  podman | docker) ;;
  *) fail "CI_CONTAINER debe ser podman o docker" ;;
esac
command -v "$ENGINE" >/dev/null 2>&1 || fail "no se encontró $ENGINE en el agente"
command -v uv >/dev/null 2>&1 || fail "uv es obligatorio"
read -r -a COMPOSE <<<"${CI_COMPOSE:-$ENGINE compose}"
"${COMPOSE[@]}" version >/dev/null 2>&1 ||
  fail "el agente no tiene '${COMPOSE[*]}': Plataforma debe instalar Compose para esta etapa"

busy=()
for port in "${PORTS[@]}"; do
  if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then busy+=("$port"); fi
done
[ ${#busy[@]} -eq 0 ] || fail "puertos ocupados en el agente: ${busy[*]} (¿otro compose corriendo?)"

PROJECT="hc-ci-events-${BUILD_NUMBER:-local}-$(random_hex 3)"
NATS_CONTAINER="$PROJECT-nats"
WORK="$(mktemp -d)"
mkdir -p "$REPORTS"
PY=(uv run --frozen python)

dc() {
  "${COMPOSE[@]}" -p "$PROJECT" -f "$COMPOSE_FILE" "$@"
}

cleanup() {
  dc logs >"$REPORTS/compose.log" 2>&1 || true
  dc down -v --remove-orphans >/dev/null 2>&1 || true
  "$ENGINE" rm -f -v "$NATS_CONTAINER" >/dev/null 2>&1 || true
  rm -rf "$WORK"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

KNOWLEDGE_DB_PASSWORD="$(random_hex 24)"
PROBLEMS_DB_PASSWORD="$(random_hex 24)"
JWKS="http://access:8002/api/access/v1/.well-known/jwks.json"
export KNOWLEDGE_SECRET_KEY PROBLEMS_SECRET_KEY
KNOWLEDGE_SECRET_KEY="$(random_hex 32)"
PROBLEMS_SECRET_KEY="$(random_hex 32)"
export KNOWLEDGE_ALLOWED_HOSTS="*" KNOWLEDGE_POSTGRES_USER=knowledge KNOWLEDGE_POSTGRES_DB=knowledge
export KNOWLEDGE_POSTGRES_PASSWORD="$KNOWLEDGE_DB_PASSWORD"
export KNOWLEDGE_DATABASE_URL="postgresql://knowledge:$KNOWLEDGE_DB_PASSWORD@knowledge-db:5432/knowledge"
export KNOWLEDGE_JWKS_URL="$JWKS" KNOWLEDGE_JWT_ISSUER=help-chair-access KNOWLEDGE_EMPRESA_ID=empresa-demo
export PROBLEMS_ALLOWED_HOSTS="*" PROBLEMS_POSTGRES_USER=problems PROBLEMS_POSTGRES_DB=problems
export PROBLEMS_POSTGRES_PASSWORD="$PROBLEMS_DB_PASSWORD"
export PROBLEMS_DATABASE_URL="postgresql://problems:$PROBLEMS_DB_PASSWORD@problems-db:5432/problems"
export PROBLEMS_JWKS_URL="$JWKS" PROBLEMS_JWT_ISSUER=help-chair-access PROBLEMS_EMPRESA_ID=empresa-demo

IDENTITY="$(random_hex 16)"
TEST_ENV=(
  SECRET_KEY="$(random_hex 32)"
  DEBUG=false
  ALLOWED_HOSTS="localhost,127.0.0.1,testserver"
  DATABASE_URL="sqlite:///$WORK/events-ci.sqlite3"
  JWKS_URL="http://$IDENTITY.invalid/.well-known/jwks.json"
  JWT_ISSUER="$IDENTITY"
  EMPRESA_ID="$IDENTITY"
)

wait_ready() {
  "${PY[@]}" - "$READY_TIMEOUT" <<'EOF'
import sys
import time
import urllib.request

deadline = time.monotonic() + float(sys.argv[1])
pending = {port: "sin respuesta" for port in range(8001, 8007)}
while pending and time.monotonic() < deadline:
    for port in list(pending):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health/ready", timeout=3) as r:
                if r.status == 200:
                    del pending[port]
        except Exception as exc:
            pending[port] = exc
    if pending:
        time.sleep(2)
for port, error in pending.items():
    print(f"puerto {port} sin /health/ready: {error}")
sys.exit(1 if pending else 0)
EOF
}

wait_nats() {
  local host="${NATS_ADDR%:*}" port="${NATS_ADDR##*:}"
  for _ in $(seq 30); do
    if (exec 3<>"/dev/tcp/$host/$port") 2>/dev/null; then return 0; fi
    sleep 1
  done
  return 1
}

run_integration() {
  env "${TEST_ENV[@]}" INTEGRATION=1 EVENTS_URL=http://127.0.0.1:8001 \
    KNOWLEDGE_URL=http://127.0.0.1:8006 "${PY[@]}" -m pytest -m integration --no-cov -rs \
    --junitxml="$REPORTS/integration-junit.xml" 2>&1 | tee "$REPORTS/integration.log"
}

run_smoke() {
  EVENTS_URL=http://127.0.0.1:8001 "${PY[@]}" scripts/smoke.py 2>&1 | tee "$REPORTS/smoke.log"
}

run_jetstream() {
  env "${TEST_ENV[@]}" NATS_TEST_URL="nats://$NATS_ADDR" "${PY[@]}" -m pytest \
    tests/test_outbox_jetstream.py --no-cov -rs --junitxml="$REPORTS/jetstream-junit.xml" 2>&1 |
    tee "$REPORTS/jetstream.log"
}

FAILED=()
step() {
  local name="$1"
  shift
  echo "== $name"
  if "$@"; then
    echo "   OK: $name"
  else
    echo "   FALLÓ: $name"
    FAILED+=("$name")
  fi
}

cd "$SERVICE_DIR" || fail "no existe $SERVICE_DIR"

echo "== Stack efímero $PROJECT (${COMPOSE[*]})"
dc up --build -d "${SERVICES[@]}" >"$REPORTS/compose-up.log" 2>&1 || {
  tail -n 40 "$REPORTS/compose-up.log"
  fail "no se pudo levantar el stack"
}
wait_ready || fail "los servicios no quedaron listos en ${READY_TIMEOUT} s"
dc exec -T events python manage.py seed_defaults >"$REPORTS/seed.log" 2>&1 || {
  cat "$REPORTS/seed.log"
  fail "seed_defaults falló"
}

"$ENGINE" run -d --name "$NATS_CONTAINER" --label hc.ci=true -p 127.0.0.1::4222 "$NATS_IMAGE" -js \
  >/dev/null || fail "no se pudo arrancar el NATS de prueba"
NATS_ADDR="$("$ENGINE" port "$NATS_CONTAINER" 4222/tcp | head -n 1 | tr -d '\r')"
wait_nats || fail "el NATS de prueba no responde en $NATS_ADDR"

step "Reglas E2E y KB real" run_integration
step "Smoke" run_smoke
step "JetStream" run_jetstream

if [ ${#FAILED[@]} -gt 0 ]; then
  fail "fallaron: ${FAILED[*]} (logs y JUnit en $REPORTS)"
fi
echo "INTEGRACIÓN OK"
