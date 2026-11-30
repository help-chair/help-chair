#!/usr/bin/env bash
# Smoke de Eventos en Kubernetes. Lo llama el pipeline de despliegue tras `helm upgrade`.
set -euo pipefail
NS="${SMOKE_NAMESPACE:?define SMOKE_NAMESPACE}"
PORT="${SMOKE_LOCAL_PORT:-18001}"
for d in events events-worker events-publisher; do
  kubectl -n "$NS" rollout status "deploy/$d" --timeout=180s
done
kubectl -n "$NS" port-forward svc/events "$PORT:8001" >/tmp/events-pf.log 2>&1 &
PF=$!
trap 'kill $PF 2>/dev/null || true' EXIT
cd "$(dirname "$0")/.."
EVENTS_URL="http://127.0.0.1:$PORT" python3 scripts/smoke.py
