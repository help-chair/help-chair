#!/usr/bin/env bash
# Instala cert-manager y los ClusterIssuer. Se ejecuta desde tu máquina con KUBECONFIG de admin.
#   CERT_MANAGER_VERSION=v1.x.y ./21-install-cert-manager.sh
set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"
: "${CERT_MANAGER_VERSION:?Define CERT_MANAGER_VERSION (consulta la última estable)}"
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
