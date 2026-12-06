#!/usr/bin/env bash
# Construye una imagen en TU máquina y la carga al containerd de la VM de testing, sin pasar por GHCR.
# Úsalo mientras la imagen no se publique en el registro (#88) o si el paquete es privado.
#
#   ./60-load-image.sh events            # etiqueta = SHA corto del commit actual
#   ./60-load-image.sh events mi-prueba  # etiqueta propia
#
# Variables: CONTAINER (podman) · USE_IAP=1 (si SSH directo no responde) · DRY_RUN=1 (solo imprime)
# Después instala el chart con la misma etiqueta y global.imagePullPolicy=IfNotPresent (lo imprime al final).
set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"

SERVICE="${1:?Uso: $0 <servicio> [etiqueta]   (events, access, requests, incidents, problems, knowledge)}"
CONTAINER="${CONTAINER:-podman}"
REPO_ROOT="$(git rev-parse --show-toplevel)"
TAG="${2:-$(git -C "$REPO_ROOT" rev-parse --short=12 HEAD)}"
IMAGE="ghcr.io/help-chair/hc-${SERVICE}:${TAG}"
[[ -d "$REPO_ROOT/services/${SERVICE}" ]] || die "no existe services/${SERVICE}"
need gcloud
need "$CONTAINER"

ssh_flags=()
[[ "${USE_IAP:-0}" == "1" ]] && ssh_flags+=(--tunnel-through-iap)

log "Construyendo ${IMAGE}"
run make -C "$REPO_ROOT/services/${SERVICE}" build TAG="$TAG" CONTAINER="$CONTAINER"

log "Cargando en ${VM_NAME} (k3s)"
if [[ "$DRY_RUN" == "1" ]]; then
  echo "[dry-run] ${CONTAINER} save ${IMAGE} | gcloud compute ssh ${VM_NAME} --zone ${GCP_ZONE} --command 'sudo k3s ctr images import -'"
else
  "$CONTAINER" save "$IMAGE" | gcloud compute ssh "$VM_NAME" --zone "$GCP_ZONE" \
    ${ssh_flags[@]+"${ssh_flags[@]}"} --command 'sudo k3s ctr images import -'
fi

echo
echo "Comprueba que quedó en el nodo:"
echo "  gcloud compute ssh ${VM_NAME} --zone ${GCP_ZONE} --command 'sudo k3s crictl images | grep hc-${SERVICE}'"
echo "Instala o actualiza el stack con esa etiqueta:"
echo "  helm upgrade --install testing platform/deploy/helm/stack -n testing --create-namespace --wait \\"
echo "    -f platform/deploy/helm/stack/values-testing.yaml --set global.tenantId=testing \\"
echo "    --set global.imageTag=${TAG} --set global.imagePullPolicy=IfNotPresent"
