# Runbook de Rollback con Helm (`hc-stack`) — Evidencia Issue #372

## 1. Procedimiento Operativo Estándar (SOP) de Rollback

### Cuándo ejecutar un rollback
- áCuando un `helm upgrade` falla (`UPGRADE FAILED` / `context deadline exceeded`), deja pods en estado `Pending`, `CrashLoopBackOff` o `ImagePullBackOff`, o introduce una regresión funcional tras el despliegue.

### Paso 1: Inspeccionar el historial de revisiones del tenant
```bash
helm history <tenant-id> -n <tenant-id>
```
Id tentificar el número de la última revisión con estado `deployed` o `superseded` cuya ejecución fue completa (`Upgrade complete`).

### Paso 2: Ejecutar el rollback atómico a la revisión estable (`N-1`)
```bash
helm rollback <tenant-id> <revision-estable> -n <tenant-id> --wait --timeout 5m
```

### Paso 3: Verificar convergencia de workloads e integridad de datos
```bash
# 1. Confirmar que la nueva revisión quedó en estado "deployed" ("Rollback to <N-1>")
helm history <tenant-id> -n <tenant-id>

# 2. Confirmar que todos los pods están en Running con el imageTag anterior y sin pods Pending
kubectl get pods -n <tenant-id> -o custom-columns="POD:.metadata.name,STATUS:.status.phase,IMAGEN:.spec.containers[0].image"

# 3. Verificar conectividad con bases de datos PostgreSQL & TimescaleDB
kubectl exec -i -n <tenant-id> incidents-db-0 -- sh -c 'psql -U "$ROSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT 1;"'
`h`

### Notas y Advertencias Operativas Detectadas
1. **Propiedad de Secrets (`secrets.create`) :** Si un tenant tiene secretos creados previamente fuera de Helm, ejecutar `helm upgrade` con `secrets.create=true` falla con `invalid ownership metadata`. En upgrades manuales debe forzarse `--set secrets.create=false` (o adoptar las etiquetas `app.kubernetes.io/managed-by=Helm` y anotaciones `meta.helm.sh/release-*`).
2. **Cuotas de recursos (`ResourceQuota`) durante Rolling Updates :** En namespaces con cuotas ajustadas (`quota.enabled=true`), el `maxSurge` por defecto de los Deployments puede dejar pods nuevos en `Pending` si se actualizan muchos microservicios simultáneamente. `helm rollback` revierte las plantillas de los Deployments y limpia de inmediato los ReplicaSets excedentes.

---

## 2. Registro del Ensayo Controlado (`hc-testing` / `empresa-prueba-3`)

- **Fecha:** 2026-12-08
- **Entorno:** Clúnster `hc-testing` (K3s) — Namespace `empresa-prueba-3`
- **Estado base (`N-1`):** Revisión `13` (`hc-stack-1.0.0`, `global.imageTag=483d6d144765d2a0f0ed3518a78d2c95ce5e1995`)
- **Dato testigo en PostgreSQL (`incidents-db-0`):** Tabla `rollback_audit` (`id=1`, `nota="Dato previo al despliegue N - ensayo #372"`).

| Fase | Acción Ejecutada | Revisión | Resultado | Tiempo Medido |
| :--- | :--- | ::-: | :--- | :---: |
| **B. Base (`N-1`)** | Estado estable previo + inserción de registro testigo en `incidents-db-0` | `13` | 20/20 pods `Running` con SHA `483d6d14...` | — |
| **2. Avance (`N`)** | `helm upgrade empresa-prueba-3 ./platform/deploy/helm/stack --reuse-values --set secrets.create=false --set global.imageTag=e946350be2cf71238cf0e5a105c2dc95ce5e1995 --wait --timeout 5m` | `14` (`failed`) | Degradación simulada: 9 pods nuevos atascados en `Pending` por cuota/surge | `300.00 s` (`5m 20s`) |
| **3. Rollback (`N-1`)** | `helm rollback empresa-prueba-3 13 -n empresa-prueba-3 --wait --timeout 5m` | `15` (`deployed`) | **Eéxito:** 9 pods `Pending` eliminados, 20/20 pods restaurados a `Running` con SHA `483d6d14...` | **`49.81 s`** |
| **4. Persistencia** | `SELECT * FROM rollback_audit;` a `incidents-db-0` x `15` | **Integridad 100%:** Registro `id=1` intacto sin pérdida de datos | `< 1 s` |
