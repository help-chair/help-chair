# Respaldos y restauración de bases de datos (`pg_dump` / `pg_restore`)

Este runbook documenta la operación, verificación y resolución de incidencias de los respaldos periódicos y la restauración de bases de datos PostgreSQL / TimescaleDB en los despliegues del stack multi-tenant (`platform/deploy/helm/stack`).

## Arquitectura de respaldos

Cuando `backups.enabled=true`, la plantilla `templates/backups.yaml` genera por cada servicio habilitado con base de datos (`$svc.enabled` y `$svc.db.enabled`) en orden alfabético:

- **`PersistentVolumeClaim` (`<servicio>-db-backups`):** Volumen `ReadWriteOnce` del tamaño configurado en `backups.storage` (por defecto `1Gi`), usando `backups.storageClass` o la clase por defecto del clúster (`local-path` en `k3s`).
- **`CronJob` (`<servicio>-db-backup`):** Ejecuta un contenedor `pg-dump` según `backups.schedule` en zona horaria `UTC`, con `concurrencyPolicy: Forbid`, `restartPolicy: Never` y `backoffLimit: 1`.

### Variables de entorno y credenciales

El contenedor `pg-dump` configura la conexión de forma dinámica para cada servicio:

- `PGHOST`: `<servicio>-db` (servicio `ClusterIP: None` / headless apuntando al pod de base de datos, por ejemplo `events-db`).
- `PGPORT`: `"5432"`.
- `PGUSER`: usuario de base de datos del servicio (`stack.dbUser`).
- `PGDATABASE`: nombre de base de datos del servicio (`stack.dbName`).
- `RETENTION_DAYS`: días de retención (por defecto `7`).
- Credenciales:
  - Si `externalRuntimeSecret` está activo: inyecta `DATABASE_URL` desde el secreto del servicio.
  - En caso contrario: inyecta `PGPASSWORD` desde la clave `POSTGRES_PASSWORD` del secreto del servicio (`<servicio>-secret`).

### Flujo interno del script de respaldo

1. **Espera de disponibilidad de red y base de datos:** Ejecuta un bucle de reintentos con `pg_isready` (`15` intentos con pausa de `2s`) para absorber retrasos iniciales de red o resolución de endpoints antes de iniciar `pg_dump`.
2. **Generación en archivo temporal:** Escribe el volcado en formato custom (`--format=custom --no-owner --no-acl`) hacia `/backups/${PGDATABASE}-${ts}.dump.tmp` (o usando `--dbname="$DATABASE_URL"` si aplica).
3. **Verificación de integridad del TOC:** Valida el archivo temporal con `pg_restore --list "$tmp" >/dev/null`.
4. **Promoción atómica y retención:** Mueve `"$tmp"` a `/backups/${PGDATABASE}-${ts}.dump` y elimina archivos `${PGDATABASE}-*.dump` anteriores a `RETENTION_DAYS - 1` días (`-mtime "+${keep_days}"`).

> **Nota sobre TimescaleDB:** Durante `pg_dump` en bases con TimescaleDB puede aparecer la advertencia `there are circular foreign-key constraints on this table: continuous_agg`. Corresponde al catálogo interno de continuous aggregates y no impide generar ni restaurar el respaldo completo.

---

## Parámetros en Helm (`values.yaml`, `values-testing.yaml`, `values-production.yaml`)

En `values.yaml`:

```yaml
backups:
  enabled: false
  schedule: "0 3 * * *"
  retentionDays: 7
  storage: 1Gi
  storageClass: ""
  resources:
    requests: {cpu: 50m, memory: 64Mi}
    limits: {cpu: 250m, memory: 256Mi}
```

---

## Consideraciones importantes al habilitar respaldos:

- Cuotas (quota.enabled=true): Asegúrate de que quota.hard.persistentvolumeclaims y quota.hard.requests.storage contemplen tanto los PVCs de las bases de datos como los PVCs *-db-backups. Con 6 servicios de base de datos y 6 PVCs de respaldo, se requieren al menos 12 PVCs en el namespace.
- Aprovisionamiento WaitForFirstConsumer: Con local-path en k3s, los PVCs pasan a Bound cuando un pod los consume y se programa en el nodo.

---

## Activación y actualización del release

Ejemplo para actualizar el namespace empresa-demo con respaldos habilitados:

```bash
export TESTING_IP=35.184.129.204
export IMAGE_TAG="$(git rev-parse HEAD)"

helm upgrade empresa-demo platform/deploy/helm/stack -n empresa-demo \
  -f platform/deploy/helm/stack/values-testing.yaml \
  --set global.tenantId="empresa-demo" \
  --set global.imageTag="$IMAGE_TAG" \
  --set "global.baseDomain=${TESTING_IP}.sslip.io" \
  --set seed.enabled=false \
  --set "global.imagePullSecrets[0].name=ghcr-pull" \
  --set backups.enabled=true \
  --wait --timeout 10m
```
Verificación de recursos creados:
```bash
kubectl -n empresa-demo get cronjobs
kubectl -n empresa-demo get pvc | grep db-backups

```

---

## Ejecución manual de un respaldo

Para probar un CronJob de respaldo bajo demanda (por ejemplo events-db-backup):
```bash
kubectl -n empresa-demo create job --from=cronjob/events-db-backup manual-events-backup-test
kubectl -n empresa-demo wait --for=condition=complete job/manual-events-backup-test --timeout=180s
kubectl -n empresa-demo logs job/manual-events-backup-test

```
Salida esperada en los logs:

- Estado inicial transitorio no response seguido de accepting connections si el endpoint tardó unos segundos en estar listo.
- Línea final: Backup completado: /backups/<bd>-<timestamp>.dump (retención: 7 días).

---

## Prueba de restauración en base temporal y limpieza

Para comprobar que un archivo .dump restaura correctamente sin afectar la base productiva/de prueba activa:

1. Crear la base de datos temporal
Ejecuta sobre el pod de base de datos correspondiente (por ejemplo events-db-0):
```bash

kubectl -n empresa-demo exec -i events-db-0 -- sh -c '
  export PGPASSWORD="$POSTGRES_PASSWORD"
  psql -h 127.0.0.1 -U "$POSTGRES_USER" -d postgres -c "DROP DATABASE IF EXISTS events_restore_test;"
  psql -h 127.0.0.1 -U "$POSTGRES_USER" -d postgres -c "CREATE DATABASE events_restore_test;"
'
```
2. Restaurar el .dump desde el PVC y verificar tablas
Monta el PVC correspondiente (por ejemplo events-db-backups) en /backups dentro de un pod temporal e inyecta el secreto del servicio (envFrom con secretRef a events-secret), exportando PGPASSWORD="$POSTGRES_PASSWORD" y pasando explícitamente host (events-db), puerto (5432) y usuario (events):
```bash
kubectl -n empresa-demo run restore-once -i --rm --restart=Never \
  --image=docker.io/timescale/timescaledb:latest-pg16 \
  --overrides='{"spec":{"containers":[{"name":"restore-once","image":"docker.io/timescale/timescaledb:latest-pg16","envFrom":[{"secretRef":{"name":"events-secret"}}],"command":["sh","-ec","export PGPASSWORD=\"$POSTGRES_PASSWORD\"; for i in $(seq 1 15); do pg_isready -h events-db -p 5432 -U events && break; sleep 2; done; pg_restore -h events-db -p 5432 -U events --no-owner --no-acl -d events_restore_test /backups/events-20261205T233851Z.dump; psql -h events-db -p 5432 -U events -d events_restore_test -c \"\\dt\""],"volumeMounts":[{"name":"backups","mountPath":"/backups"}]}],"volumes":[{"name":"backups","persistentVolumeClaim":{"claimName":"events-db-backups"}}]}}'
```
> **Sustituye** /backups/events-20261205T233851Z.dump **por el nombre exacto del archivo** .dump **generado en** /backups.

3. Eliminar la base temporal y el Job manual
Al concluir la prueba, borra la base de datos temporal y el Job manual creado:
```bash
kubectl -n empresa-demo exec -i events-db-0 -- sh -c '
  export PGPASSWORD="$POSTGRES_PASSWORD"
  psql -h 127.0.0.1 -U "$POSTGRES_USER" -d postgres -c "DROP DATABASE IF EXISTS events_restore_test;"
'
kubectl -n empresa-demo delete job manual-events-backup-test
```

| Sintoma | Causaprobable | Acción correctiva |
|--------------|--------------|--------------|
| `pg_dump` / `pg_isready` falla al inicio con `Connection refused` o `no response` | Retraso inicial en la disponibilidad del endpoint/red al arrancar el pod del `Job`. | Asegurar el bucle de espera con `pg_isready` antes de `pg_dump` en `templates/backups.yaml` (reintentos cada 2s). |
| Archivos `*.dump.tmp` de 0 bytes en `/backups` | `pg_dump` falló antes de completar el volcado y mover `.tmp` a `.dump.` | Corregir la causa del fallo de conexión/credenciales, eliminar residuales `*.tmp` en `/backups` y reejecutar el `Job`. |
| `pg_restore` intenta conectar a `/run/postgresql/.s.PGSQL.5432` | Falta `-h` y `-p` en `pg_restore` o `psql` (o variables de host/puerto vacías). | Pasar explícitamente `-h <servicio>-db -p 5432 -U <usuario>`. |
| `pg_restore` falla con `fe_sendauth: no password supplied` | Variables pasadas por `--env` en CLI sobrescritas/omitidas al usar `--overrides` con `containers`. | Incluir `envFrom` con `secretRef` hacia `<servicio>-secret` dentro de `--overrides` y exportar `PGPASSWORD="$POSTGRES_PASSWORD"`. |
| `kubectl run ... --rm` muestra `error: --rm should only be used for attached containers` | Falta `-i` (o `--attach`) junto con `--rm`. | Agregar `-i` al comando `kubectl run`. |
| `error: Invalid JSON Patch` en `--overrides` | Comillas dobles sin escapar dentro de `"command"` en JSON. | Escapar comillas internas (`\"`) o usar comillas simples dentro del comando `sh`. |

---

## Almacenamiento fuera del nodo (`backups.offsite`) y alertas ante fallo (`backups.alerts`)

### Configuración fuera del nodo (S3-compatible / GCS)

Para evitar que los respaldos dependan únicamente del nodo donde reside el `PersistentVolumeClaim` (`local-path` en `k3s`), crea el secreto `backups-offsite` en el namespace de la empresa con credenciales HMAC / S3 (`ACCESS_KEY_ID` y `SECRET_ACCESS_KEY`) y activa `backups.offsite`:

```bash
kubectl -n empresa-demo create secret generic backups-offsite \
  --from-literal=ACCESS_KEY_ID="<ACCESS_KEY>" \
  --from-literal=SECRET_ACCESS_KEY="<SECRET_KEY>"

helm upgrade empresa-demo platform/deploy/helm/stack -n empresa-demo \
  -f platform/deploy/helm/stack/values-production.yaml \
  --set global.imageTag="$IMAGE_TAG" \
  --set backups.offsite.enabled=true \
  --set backups.offsite.endpoint="[https://storage.googleapis.com](https://storage.googleapis.com)" \
  --set backups.offsite.bucket="help-chair-prod-backups" \
  --wait --timeout 10m