#!/usr/bin/env bash
# Comprueba DNS, redirección a HTTPS, emisor del certificado y respuesta del frontend y la API.
#   NS=empresa-demo ./24-verify-https.sh        (CA_FILE=hc-testing-ca.crt valida el autofirmado)
set -o pipefail
# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"
resolve_domain
NS="${NS:-empresa-demo}"
if [[ "$DRY_RUN" == "1" ]]; then
  echo "[dry-run] comprobaría ${BASE_DOMAIN} y ${NS}.${BASE_DOMAIN} (${TLS_MODE})"; exit 0
fi
need curl; need openssl
FAIL=0
ok()  { printf '  \033[1;32mok\033[0m    %s\n' "$*"; }
bad() { printf '  \033[1;31mFALLA\033[0m %s\n' "$*"; FAIL=1; }

tls=()
if [[ "$TLS_MODE" != "letsencrypt-prod" ]]; then   # autofirmado y staging no son de confianza
  if [[ -n "${CA_FILE:-}" ]]; then tls=(--cacert "$CA_FILE")
  else tls=(-k); echo "aviso: sin CA_FILE se omite la validación de la cadena (-k)"; fi
fi
case "$TLS_MODE" in
  selfsigned) want="hc-testing-ca" ;;
  letsencrypt-staging) want="STAGING" ;;
  *) want="Let's Encrypt" ;;
esac

check() {   # check <host> <ruta> <etiqueta>
  local h="$1" path="$2" label="$3" ip code issuer res=()
  [[ -n "$TESTING_IP" ]] && res=(--resolve "${h}:80:${TESTING_IP}" --resolve "${h}:443:${TESTING_IP}")
  echo "== ${label}: ${h}"
  ip="$(getent ahostsv4 "$h" 2>/dev/null | awk 'NR==1{print $1}')"
  if [[ -z "$ip" ]]; then bad "DNS: no resuelve"
  elif [[ -n "$TESTING_IP" && "$ip" != "$TESTING_IP" ]]; then bad "DNS: ${ip} (se esperaba ${TESTING_IP})"
  else ok "DNS -> ${ip}"; fi
  code="$(curl -s -o /dev/null -m 15 -w '%{http_code}' "${res[@]}" "http://${h}/")"
  if [[ "$code" == "301" || "$code" == "308" ]]; then ok "HTTP redirige a HTTPS (${code})"; else bad "HTTP respondió ${code} (se esperaba 301/308)"; fi
  issuer="$(openssl s_client -servername "$h" -connect "${TESTING_IP:-$h}:443" </dev/null 2>/dev/null | openssl x509 -noout -issuer 2>/dev/null)"
  if [[ "$issuer" == *"$want"* ]]; then ok "certificado: ${issuer}"; else bad "emisor inesperado: '${issuer}' (se esperaba ${want})"; fi
  code="$(curl -s -o /dev/null -m 15 -w '%{http_code}' "${res[@]}" "${tls[@]}" "https://${h}${path}")"
  if [[ "$code" == "200" ]]; then ok "HTTPS ${path} -> 200"; else bad "HTTPS ${path} -> ${code}"; fi
}

check "$BASE_DOMAIN" "/health/live" "sitio público (frontend)"
check "${NS}.${BASE_DOMAIN}" "/health/live" "Service Desk (frontend)"
check "${NS}.${BASE_DOMAIN}" "/api/access/v1/.well-known/jwks.json" "API de Accesos"

echo "== wildcard"
probe="probe-$RANDOM.${BASE_DOMAIN}"
if [[ -n "$(getent ahostsv4 "$probe" 2>/dev/null)" ]]; then ok "${probe} resuelve"; else bad "${probe} no resuelve: el DNS no es wildcard"; fi
exit "$FAIL"
