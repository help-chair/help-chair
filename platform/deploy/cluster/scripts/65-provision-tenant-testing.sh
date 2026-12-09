#!/usr/bin/env bash
set -euo pipefail

EMPRESA_ID="${1:?Uso: $0 <nombre-empresa> [namespace]}"
NS="${2:-$EMPRESA_ID}"

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd -- "$SCRIPT_DIR/../../.." && pwd)"
CHART_DIR="$ROOT/platform/deploy/helm/stack"
VALUES_FILE="$CHART_DIR/values-testing.yaml"

IMAGE_TAG="${IMAGE_TAG:-$(git -C "$ROOT" rev-parse HEAD)}"
BASE_DOMAIN="${BASE_DOMAIN:-help-chair.duckdns.org}"
CLUSTER_ISSUER="${CLUSTER_ISSUER:-letsencrypt-prod}"
SMTP_HOST="${SMTP_HOST:-smtp-relay.brevo.com}"
SMTP_PORT="${SMTP_PORT:-587}"
SMTP_FROM="${SMTP_FROM:-a24110120@ceti.mx}"
SMTP_SECRET_NAME="${SMTP_SECRET_NAME:-smtp-credentials}"
SMTP_SOURCE_NS="${SMTP_SOURCE_NS:-empresa-prueba-3}"

kubectl get namespace "$NS" >/dev/null 2>&1 || kubectl create namespace "$NS"

# Si aún no existe el Secret SMTP en el namespace destino, copiarlo desde el namespace de referencia
if ! kubectl -n "$NS" get secret "$SMTP_SECRET_NAME" >/dev/null 2>&1; then
  if kubectl -n "$SMTP_SOURCE_NS" get secret "$SMTP_SECRET_NAME" >/dev/null 2>&1; then
    kubectl -n "$SMTP_SOURCE_NS" get secret "$SMTP_SECRET_NAME" -o json \
      | python3 -c '
import json, sys
obj = json.load(sys.stdin)
meta = obj.get("metadata", {})
obj["metadata"] = {
    "name": meta["name"],
    "namespace": sys.argv[1],
    "labels": meta.get("labels", {}),
}
print(json.dumps(obj))
' "$NS" | kubectl apply -f -
  else
    echo "Aviso: no se encontró el Secret '$SMTP_SECRET_NAME' en '$NS' ni en '$SMTP_SOURCE_NS'." >&2
  fi
fi

helm upgrade --install "$EMPRESA_ID" "$CHART_DIR" \
  -n "$NS" \
  -f "$VALUES_FILE" \
  --force-conflicts \
  --set global.imageTag="$IMAGE_TAG" \
  --set global.baseDomain="$BASE_DOMAIN" \
  --set ingress.tls.clusterIssuer="$CLUSTER_ISSUER" \
  --set mailpit.enabled=false \
  --set smtp.host="$SMTP_HOST" \
  --set smtp.port="$SMTP_PORT" \
  --set smtp.useTls=true \
  --set smtp.from="$SMTP_FROM" \
  --set smtp.credentialsSecret="$SMTP_SECRET_NAME" \
  --set invitations.returnLink=false
