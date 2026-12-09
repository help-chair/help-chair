# Evidencia de respaldos de producción y restauración probada (#361)

## Objetivo

Registrar los tiempos de ejecución y la verificación de integridad del flujo automatizado de respaldo (`pg_dump`), replicación fuera del nodo del clúster (`rclone` sobre almacenamiento S3-compatible/GCS) y restauración (`pg_restore`) definido en `platform/deploy/helm/stack/templates/backups.yaml`.

## Configuración validada en producción (`values-production.yaml`)

- **Programación (`CronJob` por BD):** diario a las `03:00 UTC` (`0 3 * * *`) para las 6 bases de datos (`access`, `events`, `incidents`, `knowledge`, `problems`, `requests`), con `concurrencyPolicy: Forbid` y `backoffLimit: 1`.
- **Retención:** `14` días (`backups.retentionDays: 14`) tanto en almacenamiento local (`<servicio>-db-backups`) como en el repositorio externo (`backups.offsite`).
- **Almacenamiento fuera del nodo (`backups.offsite`):** contenedor `offsite-sync` (`docker.io/rclone/rclone:1.69.1`) que replica el volcado `.dump` y su huella `.sha256` mediante `rclone copy --checksum` hacia un bucket externo (GCS/S3) con reglas explícitas de salida en `NetworkPolicy`.
- **Alertas ante fallo (`backups.alerts`):**
  - Captura inmediata en el `CronJob` mediante `trap notify_failure EXIT` (emite `ALERTA_BACKUP_FALLIDO` en stderr y envía `POST` JSON al webhook configurado en `BACKUP_ALERT_WEBHOOK`).
  - Reglas `PrometheusRule` opcionales (`DatabaseBackupJobFailed` y `DatabaseBackupStale` > `26h`) cuando `backups.alerts.prometheusRule.enabled=true`.

## Resultados de la prueba cronometrada de restauración

- **Fecha de ejecución:** 2026-12-08 (UTC)
- **Entorno temporal aislado:** PostgreSQL 16 (`docker.io/library/postgres:16-alpine`), almacenamiento S3 externo fuera del nodo (`moto_server`) y cliente de replicación `rclone:1.69.1` sobre red aislada `hc-backup-verify-net`.
- **Conjunto de datos de prueba:** esquema relacional (`core_rol` con `4` registros y `core_usuario` con `2,500` registros).

| Etapa del flujo | Herramienta / Comando | Tiempo medido | Resultado y verificación |
| --- | --- | --- | --- |
| 1. Generación de volcado y validación TOC | `pg_dump --format=custom --no-owner --no-acl` + `pg_restore --list` | `0.36 s` | `access-20261208T224500Z.dump` (`18,895 bytes`) generado y validado sin errores |
| 2. Réplica fuera del nodo y descarga limpia | `rclone copy --checksum` / `rclone copyto --checksum` | `1.29 s` | Huella SHA-256 idéntica en origen y destino (`59364f9a90db38ad07dfc820bd04c7bde0a1cd2bc120dfa36a2ab95ecec1c373`) |
| 3. Restauración en base de datos temporal | `pg_restore --no-owner --no-acl -d access_restore_test` | `0.57 s` | `core_rol`: `4/4` filas; `core_usuario`: `2,500/2,500` filas (`100%` integridad) |
| **Total end-to-end** | **Volcado + Offsite + Restauración** | **`2.22 s`** | **Aprobado (RTO < 3 s para volcado de referencia)** |

## Validaciones automatizadas del chart de Helm

- `./platform/deploy/helm/check.sh`: `0` errores de `helm lint`, presupuesto de cuotas (`ResourceQuota` y `LimitRange`) validado en `dev`, `testing` y `production`, y `NetworkPolicy` verificada.
- `platform/deploy/helm/tests/test_backups.py`: `4/4` pruebas aprobadas (CronJobs y PVCs por BD, retención de 14 días en producción, contenedor `offsite-sync` con verificación SHA-256 y reglas de alerta).