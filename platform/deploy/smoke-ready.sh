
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
local_port=18001
log_file="$(mktemp)"

trap 'rm -f "$log_file"' EXIT

echo "Revisando servicios en $NAMESPACE"

for item in "${services[@]}"; do
  service="${item%%:*}"
  port="${item##*:}"

  kubectl -n "$NAMESPACE" port-forward \
    "svc/$service" "$local_port:$port" >"$log_file" 2>&1 &
  pid=$!

  ready=false

  for attempt in {1..20}; do
    if curl --silent --show-error --fail \
      --max-time 2 \
      "http://127.0.0.1:$local_port/health/ready" \
      >/dev/null 2>&1; then
      ready=true
      break
    fi
    sleep 1
  done

  if [[ "$ready" == true ]]; then
    echo "OK: $service"
  else
    echo "ERROR: $service"
    cat "$log_file"
    failed=1
  fi

  kill "$pid" 2>/dev/null || true
  wait "$pid" 2>/dev/null || true
  local_port=$((local_port + 1))
done

if [[ "$failed" -ne 0 ]]; then
  echo "Smoke test fallido"
  exit 1
fi

echo "Todos los servicios respondieron correctamente"
