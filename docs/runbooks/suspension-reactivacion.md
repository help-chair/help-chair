# Runbook: suspender y reactivar un stack de empresa

## Objetivo

Liberar memoria y CPU del clúster apagando el stack de una empresa que no se usa, sin perder sus datos, y volver a encenderlo después. Relacionado con el issue #364. El ROADMAP lo describe como "hibernación de stacks": escalar a 0 para suspender y a 1 para reactivar.

> Estado: `make tenant-suspend`, `make tenant-resume` y `make tenant-status` (issue #352). La suspensión y la reactivación se probaron en el clúster de testing el 06/12/2026 (ver "Validación del runbook"). El procedimiento manual con `kubectl` queda al final como respaldo.

## Qué se conserva y qué no

- **Se conservan:** el namespace, los PVC (datos de las BD) y los Secrets. Suspender no borra datos.
- **Se detienen:** las API, los workers, el broker, Mailpit y las BD de esa empresa (sus pods quedan en 0 réplicas).
- **Se enciende:** la página `suspendida` (un nginx mínimo del chart). Mientras dura la suspensión, el Ingress de la empresa manda todo su tráfico ahí: el navegador ve "Esta empresa está suspendida" (HTTP 503) y la API responde `503 {"code":"empresa_suspendida", ...}`.
- **Se registra el estado** en el ConfigMap `estado-empresa` del namespace (`activa` o `suspendida`, con la fecha en `desde`). Es el registro de la plataforma mientras no exista el directorio del gateway; el gateway lo podrá leer cuando se implemente.
- No uses `helm uninstall` ni borres el namespace para "suspender": el namespace se borra con todos los datos.

## Antes de empezar

1. Acceso al clúster con permisos de escritura sobre el namespace (túnel IAP y `KUBECONFIG`; ver `deploy-testing.md`, sección 2). Con solo lectura no se puede escalar.
2. Namespace de la empresa (`<empresa>-<ambiente>`, por ejemplo `empresa-demo`).
3. Avisar al equipo o a la empresa afectada: durante la suspensión no responderá.
4. **No ejecutes `helm upgrade` ni despliegues sobre ese namespace mientras esté suspendido:** Helm restablece las réplicas declaradas y reactivaría el stack sin querer.

## Procedimiento con el script (recomendado)

El script `platform/deploy/cluster/tenant_suspend.py` hace los mismos pasos de forma ordenada y segura. Solo toca objetos con la etiqueta `app.kubernetes.io/part-of=help-chair`, guarda las réplicas anteriores en la anotación `help-chair.io/before-suspend`, guarda las reglas del Ingress en `help-chair.io/rules-before-suspend` y exige `KUBE_CONTEXT` para no actuar sobre el clúster equivocado. La salida de `DRY_RUN=1` se puede copiar tal cual a una shell.

Orden al suspender: página encendida y lista → Ingress hacia la página → CronJobs → aplicaciones → broker y BD → estado `suspendida`. Al reactivar es al revés: BD y broker (espera a que estén listos) → aplicaciones (espera) → CronJobs → Ingress restaurado → página apagada → estado `activa`.

Si el chart instalado es anterior a #352 (sin página ni `estado-empresa`), el script lo avisa y solo escala las cargas; actualiza el chart para tener lo demás.

Variables: `EMPRESA` y `AMBIENTE` (o `NAMESPACE` directo), `KUBE_CONTEXT`, `DRY_RUN=1` para solo mostrar y `CONFIRMAR=1` para aplicar.

1. Simula primero, sin cambiar nada:

make tenant-suspend EMPRESA=<empresa> AMBIENTE=<ambiente> KUBE_CONTEXT=<contexto> DRY_RUN=1

2. Si el resultado es el esperado, suspende de verdad (apaga CronJobs, luego aplicaciones, luego bases de datos):

make tenant-suspend EMPRESA=<empresa> AMBIENTE=<ambiente> KUBE_CONTEXT=<contexto> CONFIRMAR=1

3. Para reactivar, primero simula y luego aplica (enciende bases de datos y espera a que estén listas, luego aplicaciones y por último CronJobs, con las réplicas guardadas):

make tenant-resume EMPRESA=<empresa> AMBIENTE=<ambiente> KUBE_CONTEXT=<contexto> DRY_RUN=1
make tenant-resume EMPRESA=<empresa> AMBIENTE=<ambiente> KUBE_CONTEXT=<contexto> CONFIRMAR=1

4. Verifica con `kubectl -n <namespace> get pods,pvc` que los pods correspondan al estado deseado y que los PVC sigan ahí, y abre `https://<empresa>.<dominio>/`: suspendida debe mostrar el aviso; reactivada, la aplicación.
5. Consulta el estado registrado:

make tenant-status EMPRESA=<empresa> AMBIENTE=<ambiente> KUBE_CONTEXT=<contexto>

Para ver todas las empresas a la vez:

kubectl get configmap -A -l app.kubernetes.io/name=estado-empresa -L help-chair.io/estado

Para revisar el script sin clúster: `make tenant-suspend-check`.

## Procedimiento manual (respaldo)

Úsalo solo si el script no está disponible. Hace lo mismo con `kubectl`.

### Suspender

1. Anota las réplicas actuales, para poder restaurarlas:

kubectl -n <namespace> get deployment,statefulset -o custom-columns=NAME:.metadata.name,REPLICAS:.spec.replicas

2. Apaga primero las aplicaciones y después las bases de datos:

kubectl -n <namespace> scale deployment --all --replicas=0
kubectl -n <namespace> scale statefulset --all --replicas=0

3. Verifica que no queden pods corriendo:

kubectl -n <namespace> get pods

y que los PVC sigan ahí:

kubectl -n <namespace> get pvc

4. Registra el estado `suspendida`:

kubectl -n <namespace> patch configmap/estado-empresa --type=merge -p '{"data":{"estado":"suspendida"}}'
kubectl -n <namespace> label configmap/estado-empresa help-chair.io/estado=suspendida --overwrite

(El procedimiento manual no cambia el Ingress: la empresa verá un error 503 genérico en vez del aviso. Para el aviso usa el script.)

### Reactivar

1. Comprueba que el clúster tiene margen para el stack (cuotas y recursos):

kubectl -n <namespace> describe resourcequota

2. Enciende primero las bases de datos y el broker, y espera a que estén listos:

kubectl -n <namespace> scale statefulset --all --replicas=1
kubectl -n <namespace> get pods

3. Enciende las aplicaciones. Por defecto el chart usa 1 réplica por servicio; si alguno tenía más, usa lo que anotaste al suspender:

kubectl -n <namespace> scale deployment --all --replicas=1
kubectl -n <namespace> get pods

4. Verifica que todos los pods queden `Running` y listos, y que los servicios respondan (`/health/ready`). Las migraciones se reintentan solas hasta que la BD responde.
5. Registra el estado `activa` (los mismos dos comandos del paso 4 de "Suspender", con `activa`) y avisa a la empresa.

## Si algo falla

- Pods que no inician: `kubectl -n <namespace> describe pod <pod>` y `logs`. Ver `falla-plataforma.md`.
- Un servicio quedó con réplicas distintas a las anotadas: ajústalo con `kubectl scale`.
- Si se desplegó algo mientras estaba suspendido y se reactivó solo, repite la suspensión y avisa a Plataforma.

## Validación del runbook

- **Clúster de testing (`hc-testing`), 06/12/2026**, namespace `empresa-demo`, con aprobación de Plataforma: dry run sin cambios, suspensión real (48 pasos) y reactivación (66 pasos) en **1 min 22 s**; todo volvió a `1/1` y los PVC se conservaron. Detalle en el issue #352.
- **Página y estado (#352):** el chart se valida con `helm lint` y `helm template` en dev, testing y producción. La página se probó con la misma imagen, usuario 101 y sistema de archivos de solo lectura: `/` responde 503 con el aviso en HTML y `/api/...` responde 503 en JSON.
- **Pruebas sin clúster:** `make tenant-suspend-check` (orden de apagado y encendido, broker con las BD, página, Ingress, estado, idempotencia y que el dry run no cambie nada).

