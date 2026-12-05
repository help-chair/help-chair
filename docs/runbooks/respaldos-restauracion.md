# Runbook: respaldos periódicos y restauración de bases de datos

## Objetivo

Definir el procedimiento para verificar los respaldos automáticos con `pg_dump`, comprobar la retención de 7 días y probar la restauración en un entorno temporal sin afectar las bases de datos activas.

Relacionado con `platform/deploy` (Deployment Management / Infrastructure and Platform Management).

## 1. Arquitectura de respaldos en el stack

Cuando `backups.enabled=true`, el chart `hc-stack` crea para cada servicio con `db.enabled: true` (`events`, `access`, `requests`, `incidents`, `problems`, `knowledge`):

- Un `PersistentVolumeClaim` dedicado: `<servicio>-db-backups` (montado en `/backups`).
- Un `CronJob` diario (`0 3 * * *` UTC por defecto): `<servicio>-db-backup`.

Cada ejecución realiza:
1. Volcado consistente en formato custom de PostgreSQL (`pg_dump --format=custom --no-owner --no-acl`) a `/backups/<db>-<YYYYMMDDTHHMMSSZ>.dump`.
2. Validación de cabecera del respaldo mediante `pg_restore --list`.
3. Purga automática de respaldos con antigüedad mayor a `backups.retentionDays` (`7` días por defecto).

## 2. Verificar los CronJobs y respaldos en Kubernetes

Con acceso al clúster (`KUBECONFIG` configurado y túnel IAP abierto si aplica; ver `docs/runbooks/deploy-testing.md`):

```bash
kubectl -n <namespace> get cronjobs
kubectl -n <namespace> get pvc | grep db-backups
