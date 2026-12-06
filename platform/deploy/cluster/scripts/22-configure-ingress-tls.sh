#!/usr/bin/env bash
# Configura Traefik (HTTPS, ExternalName) y, según TLS_MODE, el ClusterIssuer de Let's Encrypt.
#   TLS_MODE=letsencrypt-staging ACME_EMAIL=correo@ejemplo.com ./22-configure-ingress-tls.sh
set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"
MANIFESTS="$(dirname "$0")/../manifests"
need "${KUBECTL}"
resolve_domain

log "Traefik: HTTP→HTTPS y servicios ExternalName"
run "${KUBECTL}" apply -f "${MANIFESTS}/traefik-config.yaml"

case "$TLS_MODE" in
  selfsigned)
    log "TLS autofirmado: hc-selfsigned ya lo crea el script 21" ;;
  letsencrypt-*)
    : "${ACME_EMAIL:?Define ACME_EMAIL (contacto de Lets Encrypt)}"
    need envsubst
    ISSUER_NAME="$CLUSTER_ISSUER"
    if [[ "$TLS_MODE" == "letsencrypt-prod" ]]; then
      ACME_SERVER="https://acme-v02.api.letsencrypt.org/directory"
    else
      ACME_SERVER="https://acme-staging-v02.api.letsencrypt.org/directory"
    fi
    export ISSUER_NAME ACME_SERVER ACME_EMAIL
    log "ClusterIssuer ${ISSUER_NAME}"
    # shellcheck disable=SC2016  # las variables las sustituye envsubst, no el shell
    rendered="$(envsubst '${ISSUER_NAME} ${ACME_SERVER} ${ACME_EMAIL}' < "${MANIFESTS}/letsencrypt-issuer.yaml.tpl")"
    if [[ "$DRY_RUN" == "1" ]]; then printf '%s\n' "$rendered"; else printf '%s\n' "$rendered" | "${KUBECTL}" apply -f -; fi
    ;;
esac
run "${KUBECTL}" get clusterissuer
