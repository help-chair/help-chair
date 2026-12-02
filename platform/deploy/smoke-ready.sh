#!/usr/bin/env bash
set -euo pipefail

NAMESPACE="${SMOKE_NAMESPACE:-empresa-demo}"

services=(
  "events:8001"
  "access:8002"
  "requests:8003"
  "incidents:8004"
  "problems:8005"
  "knowledge:8006"
)

failed=0
log_file="$(mktemp)"
pid=

stop_forward() {
  if [[ -n "$pid" ]]; then
    kill "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
    pid=
  fi
}

trap 'stop_forward; rm -f "$log_file"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "Revisando servicios en $NAMESPACE"

for item in "${services[@]}"; do
  service="${item%%:*}"
  port="${item##*:}"

  # kubectl escoge un puerto libre. Solo se consulta tras confirmar que lo abrió.
  kubectl -n "$NAMESPACE" port-forward --address 127.0.0.1 \
    "svc/$service" ":$port" >"$log_file" 2>&1 &
  pid=$!

  status=
  ready=false
  for attempt in {1..20}; do
    kill -0 "$pid" 2>/dev/null || break
    local_port="$(sed -nE 's/^Forwarding from 127\.0\.0\.1:([0-9]+) -> [0-9]+$/\1/p' "$log_file")"
    if [[ -n "$local_port" ]] &&
      status="$(curl --silent --noproxy 127.0.0.1 --max-time 2 --output /dev/null --write-out '%{http_code}' \
        "http://127.0.0.1:$local_port/health/ready")" &&
      [[ "$status" == 2[0-9][0-9] ]]; then
      ready=true
      break
    fi
    if [[ "$attempt" -lt 20 ]]; then sleep 1; fi
  done

  if [[ "$ready" == true ]]; then
    echo "OK: $service (HTTP $status)"
  else
    echo "ERROR: $service (HTTP ${status:-sin respuesta})"
    cat "$log_file"
    failed=1
  fi

  stop_forward
done

if [[ "$failed" -ne 0 ]]; then
  echo "Smoke test fallido"
  exit 1
fi

echo "Todos los servicios respondieron correctamente"
