# Runbook: suspender y reactivar un stack de empresa

## Objetivo

Liberar memoria y CPU del clúster apagando el stack de una empresa que no se usa, sin perder sus datos, y volver a encenderlo después. Relacionado con el issue #364. El ROADMAP lo describe como "hibernación de stacks": escalar a 0 para suspender y a 1 para reactivar.

> Estado: el ROADMAP prevé un comando `make tenant-suspend`, pero **todavía no existe** en el `Makefile`. Mientras tanto el procedimiento es manual con `kubectl`, como se describe aquí. Este runbook no se ha ejecutado en el clúster real.

## Qué se conserva y qué no

- **Se conservan:** el namespace, los PVC (datos de las BD) y los Secrets. Suspender no borra datos.
- **Se detienen:** las API, los workers, el broker, Mailpit y las BD de esa empresa (sus pods quedan en 0 réplicas).
- No uses `helm uninstall` ni borres el namespace para "suspender": el namespace se borra con todos los datos.

## Antes de empezar

1. Acceso al clúster con permisos de escritura sobre el namespace (túnel IAP y `KUBECONFIG`; ver `deploy-testing.md`, sección 2). Con solo lectura no se puede escalar.
2. Namespace de la empresa (`<empresa>-<ambiente>`, por ejemplo `empresa-demo`).
3. Avisar al equipo o a la empresa afectada: durante la suspensión no responderá.
4. **No ejecutes `helm upgrade` ni despliegues sobre ese namespace mientras esté suspendido:** Helm restablece las réplicas declaradas y reactivaría el stack sin querer.

## Suspender

1. Anota las réplicas actuales, para poder restaurarlas:

kubectl -n <namespace> get deployment,statefulset -o custom-columns=NAME:.metadata.name,REPLICAS:.spec.replicas

2. Apaga primero las aplicaciones y después las bases de datos:

kubectl -n <namespace> scale deployment --all --replicas=0
kubectl -n <namespace> scale statefulset --all --replicas=0

3. Verifica que no queden pods corriendo:

kubectl -n <namespace> get pods

y que los PVC sigan ahí:

kubectl -n <namespace> get pvc

4. Registra el estado `suspendida` de la empresa en el directorio por el procedimiento real del directorio. Si esa integración todavía no existe, déjalo anotado como tarea operativa pendiente; no simules la transición.

## Reactivar

1. Comprueba que el clúster tiene margen para el stack (cuotas y recursos):

kubectl -n <namespace> describe resourcequota

2. Enciende primero las bases de datos y el broker, y espera a que estén listos:

kubectl -n <namespace> scale statefulset --all --replicas=1
kubectl -n <namespace> get pods

3. Enciende las aplicaciones. Por defecto el chart usa 1 réplica por servicio; si alguno tenía más, usa lo que anotaste al suspender:

kubectl -n <namespace> scale deployment --all --replicas=1
kubectl -n <namespace> get pods

4. Verifica que todos los pods queden `Running` y listos, y que los servicios respondan (`/health/ready`). Las migraciones se reintentan solas hasta que la BD responde.
5. Registra el estado `activa` en el directorio por el procedimiento real, y avisa a la empresa.

## Si algo falla

- Pods que no inician: `kubectl -n <namespace> describe pod <pod>` y `logs`. Ver `falla-plataforma.md`.
- Un servicio quedó con réplicas distintas a las anotadas: ajústalo con `kubectl scale`.
- Si se desplegó algo mientras estaba suspendido y se reactivó solo, repite la suspensión y avisa a Plataforma.

## Validación del runbook

Describe el procedimiento previsto en el ROADMAP con comandos estándar de `kubectl`. **No se ha ejecutado en el clúster real ni se ha confirmado con Plataforma el alcance exacto** (qué cargas se apagan). Antes de darlo por válido, una persona de otro equipo debe seguirlo en el entorno autorizado y registrar el resultado en el issue #364.

