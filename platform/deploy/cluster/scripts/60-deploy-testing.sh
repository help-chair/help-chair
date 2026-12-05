#!/usr/bin/env bash
# Despliega el stack completo en testing, migra y siembra la empresa de demostración.
#   TESTING_IP=<ip> IMAGE_TAG=<sha> ./60-deploy-testing.sh      (túnel IAP abierto y KUBECONFIG definido)
# Opcional: GHCR_USER y GHCR_TOKEN (read:packages) si las imágenes son privadas.
set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"
ROOT="$(cd "$(dirname "$0")/../../../.." && pwd)"
NS="${NS:-empresa-demo}"
IMAGE_TAG="${IMAGE_TAG:-$(git -C "$ROOT" rev-parse HEAD)}"
TESTING_IP="${TESTING_IP:-}"
need "${KUBECTL}"; need helm; need openssl
[[ -n "${GHCR_USER:-}" && -n "${GHCR_TOKEN:-}" ]] || die "Paquetes privados: define GHCR_USER y GHCR_TOKEN (read:packages)"
if [[ -z "$TESTING_IP" ]]; then
  [[ "$DRY_RUN" == "1" ]] && TESTING_IP="203.0.113.10" || die "Define TESTING_IP (IP pública de la VM)"
fi

log "Acceso al namespace ${NS} (lo crea 32-make-deployer-kubeconfig.sh)"
run "${KUBECTL}" -n "$NS" get pods >/dev/null || die "Sin acceso a ${NS}: ¿corrió el script 32 y el túnel IAP está abierto?"

if ! "${KUBECTL}" -n "$NS" get secret access-jwt >/dev/null 2>&1; then
  log "Llave de firma de Accesos (access-jwt)"
  tmp="$(mktemp)"; trap 'rm -f "$tmp"' EXIT
  run openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$tmp"
  run "${KUBECTL}" -n "$NS" create secret generic access-jwt --from-file=JWT_PRIVATE_KEY="$tmp"
fi

"${KUBECTL}" -n "$NS" get secret ghcr-pull >/dev/null 2>&1 || \
  run "${KUBECTL}" -n "$NS" create secret docker-registry ghcr-pull \
    --docker-server=ghcr.io --docker-username="$GHCR_USER" --docker-password="$GHCR_TOKEN"

for svc in problems knowledge; do
  if ! "${KUBECTL}" -n "$NS" get secret "${svc}-secret" >/dev/null 2>&1; then
    log "Secret externo para ${svc} (${svc}-secret)"
    pg_pass="$(openssl rand -hex 16)"
    sec_key="$(openssl rand -hex 32)"
    run "${KUBECTL}" -n "$NS" create secret generic "${svc}-secret" \
      --from-literal=SECRET_KEY="$sec_key" \
      --from-literal=POSTGRES_PASSWORD="$pg_pass" \
      --from-literal=DATABASE_URL="postgresql://${svc}:${pg_pass}@${svc}-db:5432/${svc}"
  fi
done

log "helm upgrade --install (migraciones por initContainer; siembra por hooks)"
run helm upgrade --install "$NS" "$ROOT/platform/deploy/helm/stack" -n "$NS" \
  -f "$ROOT/platform/deploy/helm/stack/values-testing.yaml" \
  --set global.tenantId="$NS" --set global.imageTag="$IMAGE_TAG" \
  --set "global.baseDomain=${TESTING_IP}.sslip.io" --set seed.enabled=true \
  --set "global.imagePullSecrets[0].name=ghcr-pull" \
  --wait --timeout 15m

log "Pods"
run "${KUBECTL}" -n "$NS" get pods
HOST="${NS}.${TESTING_IP}.sslip.io"
cat <<EOF

URLs (HTTP):
  Login (Accesos)   http://${HOST}/api/access/v1/login
  JWKS              http://${HOST}/api/access/v1/.well-known/jwks.json
  Eventos           http://${HOST}/api/events/v1/events
  Incidencias       http://${HOST}/api/incidents/v1/incidents/
  Problemas         http://${HOST}/api/problems/v1/problemas/
  Conocimiento      http://${HOST}/api/knowledge/v1/soluciones/?q=ejemplo
Administrador demo: admin@demo.help-chair.test
  contraseña: kubectl -n ${NS} get secret demo-admin -o jsonpath='{.data.PASSWORD}' | base64 -d; echo
Mailpit: kubectl -n ${NS} port-forward svc/mailpit 8025:8025
EOF
