#!/usr/bin/env bash
# Instala cert-manager y los ClusterIssuer. Se ejecuta desde tu máquina con KUBECONFIG de admin.
#   CERT_MANAGER_VERSION=v1.x.y ./21-install-cert-manager.sh
set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"
load_testing_env
: "${CERT_MANAGER_VERSION:?Define CERT_MANAGER_VERSION (testing.env o entorno)}"
need "${KUBECTL}"; need helm

log "cert-manager ${CERT_MANAGER_VERSION}"
run helm repo add jetstack https://charts.jetstack.io
run helm repo update
run helm upgrade --install cert-manager jetstack/cert-manager \
  --namespace cert-manager --create-namespace \
  --version "${CERT_MANAGER_VERSION}" --set crds.enabled=true --wait --timeout 5m

log "ClusterIssuer autofirmado (hc-selfsigned) y, si hay dominio, Let's Encrypt"
run "${KUBECTL}" apply -f "$(dirname "$0")/../manifests/clusterissuers.yaml"
run "${KUBECTL}" get clusterissuer

log "ClusterIssuer autofirmado (hc-selfsigned)"
for attempt in 1 2 3 4 5 6; do   # el inyector de CA tarda unos segundos tras el helm
  run "${KUBECTL}" apply -f "$(dirname "$0")/../manifests/clusterissuers.yaml" && break
  [[ "$attempt" -lt 6 ]] || die "no se pudieron crear los ClusterIssuer"
  sleep 10
done
run "${KUBECTL}" get clusterissuer
