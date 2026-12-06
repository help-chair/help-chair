# Runbook: escalado de un stack de empresa

## Objetivo

Aumentar o reducir las réplicas de un servicio cuando la carga lo pide, sin romper las cuotas del namespace. Relacionado con el issue #364.

> Hoy el escalado es **manual**. El autoescalado (HPA) no existe todavía: el README del chart lo deja para una fase posterior. Este runbook no se ha ejecutado en el clúster real.

## Qué se puede escalar

| Componente | ¿Se escala con réplicas? |
|---|---|
| API de cada servicio (Deployment `<servicio>`) | Sí. El chart usa 1 réplica por defecto. |
| Base de datos (StatefulSet `<servicio>-db`) | No. El chart la fija en 1; se ajusta con recursos (`db.resources`) y almacenamiento. |
| Broker, workers, Mailpit y consumidores de Problems | No. El chart los fija en 1. |

## Antes de escalar: medir y revisar cuotas

1. Consumo real de los pods (requiere metrics-server, que ya está en el clúster de testing):

kubectl -n <namespace> top pods

2. Cuotas del namespace y cuánto se está usando:

kubectl -n <namespace> describe resourcequota


Cuotas iniciales por instalación (ajustables, sin prometer capacidad física; ver `platform/deploy/cluster/README-isolation.md`):

| Recurso | Cuota |
|---|---|
| Requests CPU / memoria | 4 CPU / 6Gi |
| Limits CPU / memoria | 20 CPU / 12Gi |
| Pods / PVC | 40 / 12 |
| Almacenamiento solicitado | 40Gi |

El stack de producción renderizado usa 18 pods y 8,75 CPU de límites en reposo, y durante un `RollingUpdate` sube a 29 pods y 14,25 CPU. Cada réplica extra consume de ese margen.

**No subas las cuotas para ocultar que falta capacidad en el clúster.** Si una réplica no se crea, revisa los eventos de admisión y de scheduling del namespace.

## Escalar una API

1. Requiere permisos de escritura sobre el namespace (ver `deploy-testing.md`, sección 2).
2. Revisa las réplicas actuales:

kubectl -n <namespace> get deployment

3. Escala el servicio:

kubectl -n <namespace> scale deployment/<servicio> --replicas=<n>

4. Verifica:

kubectl -n <namespace> get pods
kubectl -n <namespace> top pods

Todos los pods nuevos deben quedar `Running` y listos.

## Importante: el cambio manual no es permanente

Un `helm upgrade` posterior restablece las réplicas declaradas en el chart. Si el cambio debe quedarse, hay que dejarlo en los valores del chart mediante un PR revisado por Plataforma (las réplicas se ajustan por servicio con `serviceOverrides` en el archivo de valores del ambiente, o en `services/<servicio>.yaml`, que es del equipo dueño). No edites esos archivos sin avisar a sus dueños.

## Reducir

Igual que escalar, con un número menor de réplicas. Nunca a 0 para "apagar" una empresa: para eso existe `suspension-reactivacion.md`.

## Si algo falla

- La réplica no se crea: `kubectl -n <namespace> describe pod <pod>` y los eventos del namespace; revisa cuotas.
- Un despliegue posterior deshizo el escalado: repite el procedimiento o deja el valor en el chart.
- Si el cambio empeora el servicio, vuelve al número anterior o consulta `rollback.md`.

## Validación del runbook

Reúne información del chart, de `README-isolation.md` y del ROADMAP, con comandos estándar de `kubectl`. **No se ha ejecutado en el clúster real.** Antes de darlo por válido, una persona de otro equipo debe seguirlo en el entorno autorizado y registrar el resultado en el issue #364.

