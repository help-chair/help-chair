#!/usr/bin/env bash
# Smoke de Accesos en Kubernetes. Lo llama el pipeline de despliegue tras `helm upgrade`.
# Mismo patrón que services/events/scripts/smoke-k8s.sh.
set -euo pipefail
NS="${SMOKE_NAMESPACE:?define SMOKE_NAMESPACE}"
PORT="${SMOKE_LOCAL_PORT:-18002}"
kubectl -n "$NS" wait --for=condition=Available deployment --all --timeout=180s
kubectl -n "$NS" port-forward svc/access "$PORT:8002" >/tmp/access-pf.log 2>&1 &
PF=$!
trap 'kill $PF 2>/dev/null || true' EXIT
cd "$(dirname "$0")/.."
ACCESS_URL="http://127.0.0.1:$PORT" python3 scripts/smoke.py
