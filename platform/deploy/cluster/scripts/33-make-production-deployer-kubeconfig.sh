#!/usr/bin/env bash
# Cuenta con la que Jenkins despliega en PRODUCCIÓN (#360). No es administradora del clúster:
# tiene el rol "admin" solo dentro de cada namespace <empresa>-production y del frontend global,
# más lectura/escritura de ResourceQuota y LimitRange en los de empresa (el chart los gestiona
# y el rol "admin" de Kubernetes no los permite). No puede crear namespaces ni tocar otros.
#   KUBECONFIG=kubeconfig-admin.yaml \
#     TENANTS="empresa-a-production empresa-b-production" ./33-make-production-deployer-kubeconfig.sh
# Genera kubeconfig-production.yaml (ignorado por git): súbelo a Jenkins como 'kubeconfig-production'.
# Los namespaces deben existir (los crea el alta de empresa). Al agregar una empresa, repite el
# script con la lista completa. El token caduca (DURATION, por omisión 30 días): repite para renovarlo.
set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"
TENANTS="${TENANTS:-}"
FRONTEND_NS="${FRONTEND_NS:-frontend}"
SA_NS="${SA_NS:-hc-release}"
SA="jenkins-production"
DURATION="${DURATION:-720h}"
SERVER="${KUBE_SERVER:-https://127.0.0.1:6443}"   # con túnel IAP la API queda en localhost:6443
CLUSTER_NAME="${CLUSTER_NAME:-hc-production}"
OUT="${OUT:-kubeconfig-production.yaml}"
need "${KUBECTL}"

[[ -n "${TENANTS// /}" ]] || die "Define TENANTS con los namespaces <empresa>-production (separados por espacios)"
read -r -a tenants <<< "${TENANTS//,/ }"
for ns in "${tenants[@]}"; do
  [[ "$ns" =~ ^[a-z0-9]([a-z0-9-]*[a-z0-9])?-production$ && ${#ns} -le 63 ]] || die "Namespace inválido: ${ns} (formato <empresa>-production)"
done

apply() {
  if [[ "$DRY_RUN" == "1" ]]; then printf '[dry-run] kubectl apply:\n%s\n' "$(cat)"; else "${KUBECTL}" apply -f -; fi
}

log "Los namespaces deben existir (este script no los crea)"
for ns in "${tenants[@]}" "$FRONTEND_NS"; do
  run "${KUBECTL}" get namespace "$ns" >/dev/null || die "No existe el namespace ${ns}: créalo con el alta de empresa o el procedimiento de Plataforma"
done

log "Cuenta ${SA_NS}/${SA}"
apply <<EOF
apiVersion: v1
kind: Namespace
metadata: {name: ${SA_NS}}
---
apiVersion: v1
kind: ServiceAccount
metadata: {name: ${SA}, namespace: ${SA_NS}}
EOF

for ns in "${tenants[@]}" "$FRONTEND_NS"; do
  log "Rol admin en ${ns}"
  apply <<EOF
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata: {name: ${SA}, namespace: ${ns}}
roleRef: {apiGroup: rbac.authorization.k8s.io, kind: ClusterRole, name: admin}
subjects: [{kind: ServiceAccount, name: ${SA}, namespace: ${SA_NS}}]
EOF
done

for ns in "${tenants[@]}"; do
  log "ResourceQuota y LimitRange del chart en ${ns}"
  apply <<EOF
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata: {name: ${SA}-quota, namespace: ${ns}}
rules:
- apiGroups: [""]
  resources: [resourcequotas, limitranges]
  verbs: [get, list, watch, create, update, patch]
---
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata: {name: ${SA}-quota, namespace: ${ns}}
roleRef: {apiGroup: rbac.authorization.k8s.io, kind: Role, name: ${SA}-quota}
subjects: [{kind: ServiceAccount, name: ${SA}, namespace: ${SA_NS}}]
EOF
done

[[ "$DRY_RUN" == "1" ]] && { echo "[dry-run] se generaría ${OUT}"; exit 0; }
CA="$("${KUBECTL}" config view --raw --minify -o jsonpath='{.clusters[0].cluster.certificate-authority-data}')"
TOKEN="$("${KUBECTL}" -n "${SA_NS}" create token "${SA}" --duration="${DURATION}")"
umask 077
cat > "${OUT}" <<EOF
apiVersion: v1
kind: Config
clusters:
- name: ${CLUSTER_NAME}
  cluster: {server: ${SERVER}, certificate-authority-data: ${CA}}
users:
- name: ${SA}
  user: {token: ${TOKEN}}
contexts:
- name: ${SA}@${CLUSTER_NAME}
  context: {cluster: ${CLUSTER_NAME}, user: ${SA}, namespace: ${tenants[0]}}
current-context: ${SA}@${CLUSTER_NAME}
EOF
log "Listo: ${OUT} (caduca en ${DURATION}). Súbelo a Jenkins como credencial 'kubeconfig-production'."
log "Comprobación: KUBECONFIG=${OUT} kubectl auth can-i create namespaces   # debe decir 'no'"
