#!/usr/bin/env bash
# Configura un horario automático de encendido/apagado para la VM de testing (GCP Instance Schedule).
# Por defecto: lunes a viernes, enciende 08:00 y apaga 22:00 (America/Mexico_City).
#   ./52-cluster-schedule.sh            o    make testing-schedule
#   ACTION=remove ./52-cluster-schedule.sh   (quita el horario)
set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"
need gcloud

POLICY_NAME="${POLICY_NAME:-hc-testing-schedule}"
START_CRON="${START_CRON:-0 8 * * 1-5}"
STOP_CRON="${STOP_CRON:-0 22 * * 1-5}"
TIMEZONE="${TIMEZONE:-America/Mexico_City}"
ACTION="${ACTION:-apply}"

if [[ "$ACTION" == "remove" ]]; then
  log "Desvinculando horario ${POLICY_NAME} de ${VM_NAME}"
  run gcloud compute instances remove-resource-policies "${VM_NAME}" \
    --zone "${GCP_ZONE}" --resource-policies "${POLICY_NAME}" || true
  run gcloud compute resource-policies delete "${POLICY_NAME}" \
    --region "${GCP_REGION}" --quiet || true
  log "Horario eliminado."
  exit 0
fi

log "Creando política ${POLICY_NAME} (${START_CRON} / ${STOP_CRON} ${TIMEZONE})"
if ! gcloud compute resource-policies describe "${POLICY_NAME}" --region "${GCP_REGION}" >/dev/null 2>&1; then
  run gcloud compute resource-policies create instance-schedule "${POLICY_NAME}" \
    --region "${GCP_REGION}" \
    --vm-start-schedule "${START_CRON}" \
    --vm-stop-schedule "${STOP_CRON}" \
    --timezone "${TIMEZONE}" \
    --description "Encendido/apagado automático de ${VM_NAME} para ahorro de créditos"
else
  log "La política ${POLICY_NAME} ya existe en ${GCP_REGION}"
fi

log "Asignando ${POLICY_NAME} a ${VM_NAME}"
run gcloud compute instances add-resource-policies "${VM_NAME}" \
  --zone "${GCP_ZONE}" --resource-policies "${POLICY_NAME}"
log "Horario aplicado. Recuerda avisar al equipo el horario activo."
