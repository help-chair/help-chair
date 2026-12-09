#!/usr/bin/env bash
# Funciones comunes de los scripts del clúster. Se carga con: source "$(dirname "$0")/lib.sh"
# DRY_RUN=1 imprime los comandos en lugar de ejecutarlos (sirve para ensayar sin gcloud ni kubectl).

DRY_RUN="${DRY_RUN:-0}"
KUBECTL="${KUBECTL:-kubectl}"

log() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
die() { printf '\033[1;31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }

run() {
  if [[ "$DRY_RUN" == "1" ]]; then
    printf '[dry-run] %s\n' "$*"
  else
    "$@"
  fi
}

need() {
  [[ "$DRY_RUN" == "1" ]] && return 0
  command -v "$1" >/dev/null 2>&1 || die "falta '$1' en el PATH"
}

# Valores por defecto de la VM de testing (se pueden cambiar con variables de entorno)
GCP_ZONE="${GCP_ZONE:-us-central1-a}"
# shellcheck disable=SC2034  # la usan los scripts que cargan este archivo
GCP_REGION="${GCP_ZONE%-*}"
VM_NAME="${VM_NAME:-hc-testing}"

# Los valores salen del entorno o de platform/deploy/cluster/testing.env (no versionado).
# El entorno manda: testing.env solo rellena lo que falta.
load_testing_env() {
  local file="${TESTING_ENV:-$(dirname "${BASH_SOURCE[0]}")/../testing.env}" line key val
  [[ -f "$file" ]] || return 0
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%%#*}"
    [[ "$line" == *=* ]] || continue
    key="${line%%=*}"; key="${key//[[:space:]]/}"
    [[ "$key" =~ ^[A-Z][A-Z0-9_]*$ ]] || continue
    val="${line#*=}"; val="${val#"${val%%[![:space:]]*}"}"; val="${val%"${val##*[![:space:]]}"}"
    [[ -n "${!key:-}" ]] || export "$key=$val"
  done < "$file"
}

resolve_domain() {
  load_testing_env
  # JCasC no admite valores vacíos: "auto" y "pendiente" significan "sin definir".
  if [[ "${BASE_DOMAIN:-}" == "auto" ]]; then BASE_DOMAIN=""; fi
  if [[ "${TESTING_IP:-}" == "pendiente" ]]; then TESTING_IP=""; fi
  BASE_DOMAIN="${BASE_DOMAIN:-}"; TESTING_IP="${TESTING_IP:-}"
  TLS_MODE="${TLS_MODE:-selfsigned}"
  if [[ -z "$TESTING_IP" && -z "$BASE_DOMAIN" ]]; then
    [[ "$DRY_RUN" == "1" ]] || die "Define TESTING_IP o BASE_DOMAIN (entorno o testing.env)"
    TESTING_IP="203.0.113.10"
  fi
  [[ -n "$BASE_DOMAIN" ]] || BASE_DOMAIN="${TESTING_IP}.sslip.io"
  case "$TLS_MODE" in
    selfsigned)          CLUSTER_ISSUER="hc-selfsigned" ;;
    letsencrypt-staging) CLUSTER_ISSUER="letsencrypt-staging" ;;
    letsencrypt-prod)    CLUSTER_ISSUER="letsencrypt-prod" ;;
    *) die "TLS_MODE debe ser selfsigned, letsencrypt-staging o letsencrypt-prod" ;;
  esac
  export TESTING_IP BASE_DOMAIN TLS_MODE CLUSTER_ISSUER
}
