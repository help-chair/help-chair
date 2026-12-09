#!/usr/bin/env bash
# Escaneos de seguridad (#355). Uso: scan.sh deps | images | zap | ignore-check
# Los reportes quedan en .security-reports/ (relativo a la raíz del repo).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$ROOT"
REPORTS=".security-reports"
IGNOREFILE="platform/deploy/security/.trivyignore"
SERVICES=(events access requests incidents problems knowledge)
TRIVY_IMAGE="${TRIVY_IMAGE:-docker.io/aquasec/trivy:0.76.2}"  # misma versión que la imagen de Jenkins
ZAP_IMAGE="${ZAP_IMAGE:-ghcr.io/zaproxy/zaproxy:stable}"
mkdir -p "$REPORTS"

engine() {
  local e="${CI_CONTAINER:-}"
  [ -n "$e" ] || e="$(command -v podman || command -v docker || true)"
  [ -n "$e" ] || { echo "Falta un motor de contenedores (podman o docker) en el agente." >&2; exit 1; }
  echo "$e"
}

ignore_check() {
  # Cada excepción necesita un motivo: "CVE-AAAA-NNNN  # motivo, responsable, fecha"
  local bad=0 line
  while IFS= read -r line; do
    case "$line" in ''|'#'*) continue ;; esac
    case "$line" in *'#'*[![:space:]]*) ;; *) echo "Excepción sin motivo en $IGNOREFILE: $line" >&2; bad=1 ;; esac
  done < "$IGNOREFILE"
  return "$bad"
}

deps() {
  local fail=0 s
  for s in "${SERVICES[@]}"; do
    # --no-deps: requirements.txt ya trae todas las versiones fijadas.
    uvx --quiet pip-audit -r "services/$s/requirements.txt" --no-deps --disable-pip \
      -f json -o "$REPORTS/pip-audit-$s.json" || { echo "pip-audit: hallazgos en $s" >&2; fail=1; }
  done
  (cd frontend && npm audit --omit=dev --audit-level=high --json > "../$REPORTS/npm-audit-frontend.json") \
    || { echo "npm audit: hallazgos en frontend" >&2; fail=1; }
  return "$fail"
}

trivy_run() {
  if command -v trivy >/dev/null 2>&1; then
    trivy "$@"
  else
    "$(engine)" run --rm -e TRIVY_USERNAME -e TRIVY_PASSWORD -v "$ROOT:/work" -w /work "$TRIVY_IMAGE" "$@"
  fi
}

images() {
  [[ "${IMAGE_TAG:-}" =~ ^[0-9a-f]{40}$ ]] || { echo "IMAGE_TAG debe ser el SHA completo ya publicado en GHCR." >&2; exit 1; }
  ignore_check
  local fail=0 s code
  for s in "${SERVICES[@]}" frontend; do
    # Falla solo con vulnerabilidades CRITICAL que no estén justificadas en .trivyignore.
    # Código 5 = hallazgos; otro distinto de 0 = Trivy no pudo escanear (credenciales, imagen
    # inexistente o red). Se informa aparte para no confundirlo con vulnerabilidades.
    code=0
    trivy_run image --severity CRITICAL --exit-code 5 --ignorefile "$IGNOREFILE" \
      --format json -o "$REPORTS/trivy-$s.json" "ghcr.io/help-chair/hc-$s:$IMAGE_TAG" || code=$?
    case "$code" in
      0) echo "trivy: hc-$s sin críticas sin justificar" ;;
      5) echo "trivy: críticas sin justificar en hc-$s (ver $REPORTS/trivy-$s.json)" >&2; fail=1 ;;
      *) echo "trivy: no se pudo escanear hc-$s:$IMAGE_TAG (código $code: ¿credenciales de GHCR o imagen inexistente?)" >&2; fail=1 ;;
    esac
  done
  return "$fail"
}

zap() {
  local url="${TARGET_URL:-}"
  [[ "$url" =~ ^https?://([a-z0-9.-]+)(:[0-9]+)?(/.*)?$ ]] || { echo "TARGET_URL debe ser una URL http(s)." >&2; exit 1; }
  # Solo ambientes de testing o locales; nunca producción.
  [[ "${BASH_REMATCH[1]}" =~ (\.sslip\.io|\.testing\.help-chair\.com|(^|\.)testing\.help-chair\.duckdns\.org|^localhost)$ ]] \
    || { echo "ZAP solo se ejecuta contra testing (*.sslip.io, *.testing.help-chair.com, testing.help-chair.duckdns.org o localhost)." >&2; exit 1; }
  chmod 0777 "$REPORTS"
  local code=0
  "$(engine)" run --rm -v "$ROOT/$REPORTS:/zap/wrk:rw" "$ZAP_IMAGE" \
    zap-baseline.py -t "$url" -r zap-baseline.html -J zap-baseline.json || code=$?
  # 0 = sin hallazgos, 2 = solo advertencias (se archivan); 1 o más = falla real.
  [ "$code" -eq 0 ] || [ "$code" -eq 2 ] || exit "$code"
}

case "${1:-}" in
  deps) deps ;;
  images) images ;;
  zap) zap ;;
  ignore-check) ignore_check ;;
  *) echo "Uso: $0 deps | images | zap | ignore-check" >&2; exit 2 ;;
esac
