# Runbook: rollback de un despliegue

## Objetivo

Regresar un stack de empresa a una versión anterior cuando una actualización provoca problemas, sin depender de una sola persona. Relacionado con el issue #364 y con `docs/runbooks/deploy-testing.md`.

## Cuándo usarlo

- Después de un `helm upgrade` los pods no inician, reinician en bucle o el servicio no responde.
- Una imagen nueva rompe un servicio que antes funcionaba.

En **producción**, el job `deploy-production` ya revierte solo si fallan el upgrade o los smoke tests (ver `despliegue-produccion.md`). Este runbook sirve para revertir a mano: si el rollback automático también falló (código 3) o si el problema aparece después del despliegue. El reporte `.release-reports/production-<versión>.json` del build trae la revisión de origen de cada release.

Si el problema es de la plataforma (clúster apagado, túnel caído, sin acceso) y no de la versión desplegada, usa el runbook de falla de plataforma.

## Antes de empezar

1. Acceso al clúster con permisos de despliegue: túnel IAP abierto y `KUBECONFIG` apuntando al archivo que dio Plataforma (ver `deploy-testing.md`, sección 2). Con permisos de solo lectura se puede consultar, pero no revertir.
2. Tener a la mano el namespace y el nombre de la release. En el stack de ejemplo ambos son `empresa-demo`. Con varios ambientes, namespace y release son `<empresa>-<ambiente>`.
3. No ejecutar sobre un entorno compartido sin avisar al equipo que lo usa.

## Paso a paso

1. **Confirmar el problema.**

kubectl -n <namespace> get pods
kubectl -n <namespace> describe pod <nombre-del-pod>
kubectl -n <namespace> logs <nombre-del-pod>

Anota el servicio afectado, la fecha y el mensaje de error. No incluyas contraseñas ni tokens.

2. **Ver el historial de la release.**

helm history <release> -n <namespace>

La revisión a la que se vuelve se elige a partir de este historial real: la última con estado `deployed` antes del cambio problemático.

3. **Revertir.**
helm rollback <release> -n <namespace> <revision>


4. **Verificar.**
kubectl -n <namespace> get pods

Todos los pods deben quedar en `Running` y listos. Si hay un servicio dudoso, comprueba `/health/ready` o sus logs.

5. **Avisar** al equipo dueño del servicio y registrar la prueba (ver "Registro").

## Migraciones de base de datos

Un rollback de Helm **no revierte cambios de base de datos**. Cada servicio corre `manage.py migrate` en un initContainer cuando arranca. Si la versión que falló aplicó migraciones, la versión anterior puede encontrarse con un esquema más nuevo. Antes de revertir, revisa con el equipo dueño si esa versión incluyó migraciones y cómo se recuperan. No borres volúmenes (PVC) para "arreglarlo": los PVC y los Secret se conservan a propósito para no perder datos.

Para que el rollback sea seguro, cada versión debe traer solo migraciones compatibles con la anterior. La política, sus límites y el verificador automático están en [`migraciones-compatibles.md`](migraciones-compatibles.md). Si la versión que falló trae una migración marcada como `# migracion-destructiva`, el regreso es restaurando el respaldo, no solo con `helm rollback`.

## Si el rollback falla

- Revisa de nuevo `helm history` y los eventos del pod.
- Confirma que la imagen de esa revisión existe en GHCR y que el clúster puede descargarla.
- Si sigue sin resolverse, escala a Plataforma y consulta `deploy-testing.md`, sección 9 (problemas frecuentes).

## Registro

Anota para cada rollback: fecha, persona, namespace, revisión de origen y de destino, SHA de la imagen, comandos ejecutados, resultado y problemas encontrados.

## Validación del runbook

Este documento reúne procedimientos ya descritos en el repositorio. **No se ha ejecutado paso a paso en el clúster real.** Antes de darlo por válido, una persona de otro equipo debe seguirlo con permisos de despliegue y registrar el resultado en el issue #364.