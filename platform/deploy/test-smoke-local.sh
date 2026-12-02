#!/usr/bin/env bash
set -euo pipefail

SCRIPT="${1:-$(dirname "$0")/smoke-ready.sh}"
bash -n "$SCRIPT"

TEMP="$(mktemp -d)"
trap 'rm -rf "$TEMP"' EXIT
export SMOKE_NAMESPACE=empresa-smoke
export SMOKE_TEST_DIR="$TEMP"

cat > "$TEMP/kubectl" <<'MOCK'
#!/usr/bin/env bash
set -eu
[[ "$#" == 7 && "$1 $2 $3 $4 $5" == '-n empresa-smoke port-forward --address 127.0.0.1' ]]
printf '%s %s\n' "$6" "$7" >> "$SMOKE_TEST_DIR/forwards"
if [[ "${SIMULATE_FAILURE:-}" == bind && "$6" == svc/requests ]]; then
  echo 'error: no se pudo abrir el port-forward' >&2
  exit 1
fi
printf 'Forwarding from 127.0.0.1:1%s -> %s\n' "${7#:}" "${7#:}"
exec /bin/sleep 120
MOCK

cat > "$TEMP/curl" <<'MOCK'
#!/usr/bin/env bash
set -eu
url="${!#}"
case "$url" in
  http://127.0.0.1:1800[1-6]/health/ready) ;;
  *) exit 2 ;;
esac
if [[ "$url" == *:18003/* ]]; then
  case "${SIMULATE_FAILURE:-}" in
    unavailable) printf 503; exit 0 ;;
    redirect) printf 302; exit 0 ;;
    bind) touch "$SMOKE_TEST_DIR/unexpected-probe"; exit 2 ;;
  esac
fi
printf 200
MOCK

cat > "$TEMP/sleep" <<'MOCK'
#!/usr/bin/env bash
# Cede tiempo al proceso simulado sin esperar el plazo real de reintentos.
exec /bin/sleep 0.02
MOCK

chmod +x "$TEMP/kubectl" "$TEMP/curl" "$TEMP/sleep"

run_case() {
  local scenario="$1" expected_status="$2" expected_ready="$3"
  local status=0
  : > "$TEMP/forwards"
  PATH="$TEMP:$PATH" SIMULATE_FAILURE="$scenario" bash "$SCRIPT" > "$TEMP/run.log" 2>&1 || status=$?
  cat "$TEMP/run.log"
  [[ "$status" == "$expected_status" ]]
  [[ "$(grep -c '^OK:' "$TEMP/run.log" || true)" == "$expected_ready" ]]
  diff -u - "$TEMP/forwards" <<'SERVICES'
svc/events :8001
svc/access :8002
svc/requests :8003
svc/incidents :8004
svc/problems :8005
svc/knowledge :8006
SERVICES
}

echo 'Caso 1: los seis servicios responden'
run_case ready 0 6

echo 'Caso 2: Requests responde 503'
run_case unavailable 1 5
grep -q '^ERROR: requests (HTTP 503)' "$TEMP/run.log"

echo 'Caso 3: Requests redirige'
run_case redirect 1 5
grep -q '^ERROR: requests (HTTP 302)' "$TEMP/run.log"

echo 'Caso 4: el port-forward de Requests falla'
run_case bind 1 5
grep -q '^ERROR: requests (HTTP sin respuesta)' "$TEMP/run.log"
[[ ! -e "$TEMP/unexpected-probe" ]]

echo 'PRUEBAS LOCALES CORRECTAS (simuladas, sin Kubernetes)'
