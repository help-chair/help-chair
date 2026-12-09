#!/usr/bin/env bash
# Script para publicar la imagen de Incidents en GitHub Container Registry (GHCR).
# Requiere: podman, GHCR_USERNAME y GHCR_TOKEN configurados como variables de entorno.
#
# Uso:
#   export GHCR_USERNAME=tu-usuario
#   export GHCR_TOKEN=tu-pat-de-github
#   ./scripts/publish-ghcr.sh [TAG]
#
# Si no se pasa TAG, se usa el short hash del commit actual.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVICE_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
IMAGE="ghcr.io/help-chair/hc-incidents"

TAG="${1:-$(cd "$SERVICE_DIR" && git rev-parse --short HEAD 2>/dev/null || echo "latest")}"

echo "=== Publicando Imagen de Incidents en GHCR ==="
echo "Imagen: $IMAGE"
echo "Tag:    $TAG"
echo ""

# Verificar que podman esté disponible
if ! command -v podman &> /dev/null; then
    echo "ERROR: podman no está instalado o no está en el PATH."
    exit 1
fi

# Verificar credenciales
if [ -z "${GHCR_USERNAME:-}" ] || [ -z "${GHCR_TOKEN:-}" ]; then
    echo "ERROR: Debes definir GHCR_USERNAME y GHCR_TOKEN."
    echo "  export GHCR_USERNAME=tu-usuario"
    echo "  export GHCR_TOKEN=tu-pat-de-github"
    exit 1
fi

# Verificar que la imagen exista localmente
if ! podman image exists "$IMAGE:$TAG" 2>/dev/null; then
    echo "ERROR: La imagen $IMAGE:$TAG no existe localmente."
    echo "   Construyela primero con:"
    echo "   podman build -t $IMAGE:$TAG -f services/incidents/Dockerfile services/incidents"
    exit 1
fi

# Hacer login a GHCR
echo "-> Iniciando sesión en ghcr.io..."
echo "$GHCR_TOKEN" | podman login ghcr.io -u "$GHCR_USERNAME" --password-stdin

# Push del tag específico
echo "-> Subiendo $IMAGE:$TAG..."
podman push "$IMAGE:$TAG"

# Tag y push de latest (solo si no es el tag latest ya)
if [ "$TAG" != "latest" ]; then
    echo "-> Taggeando como $IMAGE:latest..."
    podman tag "$IMAGE:$TAG" "$IMAGE:latest"
    echo "-> Subiendo $IMAGE:latest..."
    podman push "$IMAGE:latest"
fi

echo ""
echo "=== Publicación completada ==="
echo "Imagen disponible en:"
echo "  ghcr.io/help-chair/hc-incidents:$TAG"
echo "  ghcr.io/help-chair/hc-incidents:latest"
echo ""
echo "Para descargar y ejecutar:"
echo "  podman pull ghcr.io/help-chair/hc-incidents:$TAG"
echo "  podman run -d -p 8004:8004 -e DATABASE_URL=\"...\" -e SECRET_KEY=\"...\" ghcr.io/help-chair/hc-incidents:$TAG"