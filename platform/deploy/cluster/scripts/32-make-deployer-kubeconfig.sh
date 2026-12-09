#!/usr/bin/env bash
# Cuenta con la que Jenkins despliega en UN namespace de empresa (no es administrador del clúster).
#   KUBECONFIG=kubeconfig-admin.yaml NS=empresa-demo ./32-make-deployer-kubeconfig.sh
# Genera kubeconfig-deployer-<ns>.yaml (ignorado por git): súbelo a Jenkins como credencial de archivo.
# El token caduca (DURATION, por omisión 30 días): repite el script para renovarlo.
set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"
NS="${NS:-empresa-demo}"
SA="jenkins-deployer"
DURATION="${DURATION:-720h}"
SERVER="${KUBE_SERVER:-https://127.0.0.1:6443}"   # el túnel IAP deja la API en localhost:6443
OUT="${OUT:-kubeconfig-deployer-${NS}.yaml}"
need "${KUBECTL}"

apply() {
  if [[ "$DRY_RUN" == "1" ]]; then printf '[dry-run] kubectl apply:\n%s\n' "$(cat)"; else "${KUBECTL}" apply -f -; fi
}

log "Namespace, cuenta y permisos (rol admin solo dentro de ${NS})"
FRONTEND_NS="${FRONTEND_NS:-frontend}"
apply <<EOF
apiVersion: v1
kind: Namespace
metadata: {name: ${NS}}
---
apiVersion: v1
kind: Namespace
metadata: {name: ${FRONTEND_NS}}
---
apiVersion: v1
kind: ServiceAccount
metadata: {name: ${SA}, namespace: ${NS}}
---
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata: {name: ${SA}, namespace: ${NS}}
roleRef: {apiGroup: rbac.authorization.k8s.io, kind: ClusterRole, name: admin}
subjects: [{kind: ServiceAccount, name: ${SA}, namespace: ${NS}}]
---
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata: {name: ${SA}, namespace: ${FRONTEND_NS}}
roleRef: {apiGroup: rbac.authorization.k8s.io, kind: ClusterRole, name: admin}
subjects: [{kind: ServiceAccount, name: ${SA}, namespace: ${NS}}]
EOF

[[ "$DRY_RUN" == "1" ]] && { echo "[dry-run] se generaría ${OUT}"; exit 0; }
CA="$("${KUBECTL}" config view --raw --minify -o jsonpath='{.clusters[0].cluster.certificate-authority-data}')"
TOKEN="$("${KUBECTL}" -n "${NS}" create token "${SA}" --duration="${DURATION}")"
umask 077
cat > "${OUT}" <<EOF
apiVersion: v1
kind: Config
clusters:
- name: hc-testing
  cluster: {server: ${SERVER}, certificate-authority-data: ${CA}}
users:
- name: ${SA}
  user: {token: ${TOKEN}}
contexts:
- name: ${SA}@hc-testing
  context: {cluster: hc-testing, user: ${SA}, namespace: ${NS}}
current-context: ${SA}@hc-testing
EOF
log "Listo: ${OUT} (caduca en ${DURATION}). Súbelo a Jenkins como credencial 'kubeconfig-deployer'."
