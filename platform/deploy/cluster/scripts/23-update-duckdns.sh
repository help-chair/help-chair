#!/usr/bin/env bash
# Apunta <DUCKDNS_DOMAIN>.duckdns.org (y sus subdominios) a la IP de la VM.
#   DUCKDNS_TOKEN=... DUCKDNS_DOMAIN=help-chair TESTING_IP=<ip> ./23-update-duckdns.sh
set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"
load_testing_env
: "${DUCKDNS_DOMAIN:?Define DUCKDNS_DOMAIN}"; : "${TESTING_IP:?Define TESTING_IP}"
if [[ "$DRY_RUN" == "1" ]]; then
  echo "[dry-run] actualizaría ${DUCKDNS_DOMAIN}.duckdns.org -> ${TESTING_IP}"; exit 0
fi
: "${DUCKDNS_TOKEN:?Define DUCKDNS_TOKEN (no lo guardes en archivos)}"
need curl
# La URL con el token viaja por stdin: no aparece en la lista de procesos.
resp="$(printf 'url = "https://www.duckdns.org/update?domains=%s&token=%s&ip=%s"\n' \
  "$DUCKDNS_DOMAIN" "$DUCKDNS_TOKEN" "$TESTING_IP" | curl -fsS -K -)"
[[ "$resp" == "OK"* ]] || die "DuckDNS respondió '${resp}': revisa el subdominio y el token"
log "${DUCKDNS_DOMAIN}.duckdns.org -> ${TESTING_IP}"
echo "Comprueba el wildcard:  dig +short probe.${DUCKDNS_DOMAIN}.duckdns.org"
