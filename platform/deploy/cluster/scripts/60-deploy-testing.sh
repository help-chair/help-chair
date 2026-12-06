#!/usr/bin/env bash
# Despliega en testing el frontend global y el stack de la empresa de ejemplo, con HTTPS.
#   IMAGE_TAG=<sha> GHCR_USER=... GHCR_TOKEN=... ./60-deploy-testing.sh
# Dominio y TLS: TESTING_IP, BASE_DOMAIN y TLS_MODE (entorno o testing.env). Sin dominio: <IP>.sslip.io autofirmado.
set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"
ROOT="$(cd "$(dirname "$0")/../../../.." && pwd)"
NS="${NS:-empresa-demo}"
FRONTEND_NS="${FRONTEND_NS:-frontend}"
IMAGE_TAG="${IMAGE_TAG:-$(git -C "$ROOT" rev-parse HEAD)}"
FRONTEND_TAG="${FRONTEND_TAG:-$IMAGE_TAG}"
need "${KUBECTL}"; need helm; need openssl
resolve_domain
[[ -n "${GHCR_USER:-}" && -n "${GHCR_TOKEN:-}" ]] || die "Paquetes privados: define GHCR_USER y GHCR_TOKEN (read:packages)"

log "Acceso a los namespaces (los crea 32-make-deployer-kubeconfig.sh)"
for ns in "$NS" "$FRONTEND_NS"; do
  run "${KUBECTL}" -n "$ns" get pods >/dev/null || die "Sin acceso a ${ns}: ¿corrió el script 32 y el túnel IAP está abierto?"
done

if ! "${KUBECTL}" -n "$NS" get secret access-jwt >/dev/null 2>&1; then
  log "Llave de firma de Accesos (access-jwt)"
  tmp="$(mktemp)"; trap 'rm -f "$tmp"' EXIT
  run openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$tmp"
  run "${KUBECTL}" -n "$NS" create secret generic access-jwt --from-file=JWT_PRIVATE_KEY="$tmp"
fi

for ns in "$NS" "$FRONTEND_NS"; do
  "${KUBECTL}" -n "$ns" get secret ghcr-pull >/dev/null 2>&1 || \
    run "${KUBECTL}" -n "$ns" create secret docker-registry ghcr-pull \
      --docker-server=ghcr.io --docker-username="$GHCR_USER" --docker-password="$GHCR_TOKEN"
done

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

log "Frontend global (${FRONTEND_NS}) para ${BASE_DOMAIN}"
run helm upgrade --install frontend "$ROOT/platform/deploy/helm/frontend" -n "$FRONTEND_NS" \
  --set image.tag="$FRONTEND_TAG" --set baseDomain="$BASE_DOMAIN" \
  --set "imagePullSecrets[0].name=ghcr-pull" \
  --set ingress.tls.enabled=true --set ingress.tls.clusterIssuer="$CLUSTER_ISSUER" \
  --wait --timeout 5m

log "Stack de ${NS} (migraciones por initContainer; siembra por hooks)"
run helm upgrade --install "$NS" "$ROOT/platform/deploy/helm/stack" -n "$NS" \
  -f "$ROOT/platform/deploy/helm/stack/values-testing.yaml" \
  --set global.tenantId="$NS" --set global.imageTag="$IMAGE_TAG" \
  --set global.baseDomain="$BASE_DOMAIN" --set seed.enabled=true \
  --set ingress.tls.enabled=true --set ingress.tls.clusterIssuer="$CLUSTER_ISSUER" \
  --set frontend.externalName="frontend.${FRONTEND_NS}.svc.cluster.local" \
  --set "global.imagePullSecrets[0].name=ghcr-pull" \
  --wait --timeout 15m

log "Pods"
run "${KUBECTL}" -n "$FRONTEND_NS" get pods
run "${KUBECTL}" -n "$NS" get pods
HOST="${NS}.${BASE_DOMAIN}"
cat <<EOF

URLs (HTTPS, certificado: ${TLS_MODE}):
  Sitio público     https://${BASE_DOMAIN}/
  Service Desk      https://${HOST}/
  Login (Accesos)   https://${HOST}/api/access/v1/login
  JWKS              https://${HOST}/api/access/v1/.well-known/jwks.json
  Eventos           https://${HOST}/api/events/v1/events
  Incidencias       https://${HOST}/api/incidents/v1/incidents/
  Problemas         https://${HOST}/api/problems/v1/problemas/
  Conocimiento      https://${HOST}/api/knowledge/v1/soluciones/?q=ejemplo
Administrador demo: admin@demo.help-chair.test
  contraseña: kubectl -n ${NS} get secret demo-admin -o jsonpath='{.data.PASSWORD}' | base64 -d; echo
EOF
if [[ "$TLS_MODE" == "selfsigned" ]]; then
  echo "Certificado autofirmado: el navegador avisará hasta importar la CA (la exporta Plataforma):"
  echo "  kubectl -n cert-manager get secret hc-testing-ca -o jsonpath='{.data.tls\\.crt}' | base64 -d > hc-testing-ca.crt"
fi
echo "Comprobación: NS=${NS} make testing-verify"
