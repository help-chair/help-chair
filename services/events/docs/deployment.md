# Eventos en el stack de testing

> Valores del chart: [`platform/deploy/helm/stack/services/events.yaml`](../../../platform/deploy/helm/stack/services/events.yaml). Guía del chart: [`platform/deploy/helm/stack/README.md`](../../../platform/deploy/helm/stack/README.md). Los valores los edita este equipo; el chart base, Plataforma.

## 1. Qué corre

| Recurso | Qué es | Comando |
|---|---|---|
| `events` (Deployment) | La API (gunicorn), con las sondas `/health/live` y `/health/ready` | imagen `hc-events` |
| initContainer `migrate` | Migraciones y valores por defecto antes de arrancar la app (crea la extensión `timescaledb`; `seed_defaults` solo crea lo que falta) | `manage.py migrate --noinput && manage.py seed_defaults` |
| `events-routing` (Deployment) | Entrega los envíos de las reglas 6, 7 y 9 a Incidencias y Problemas y cierra las encuestas vencidas de la regla 2 | `manage.py retry_routing --loop --interval 5` |
| `events-outbox` (Deployment) | Publica en JetStream lo que quedó en `outbox_message`, incluidos los envíos a Accesos y Peticiones (reglas 4, 5 y 8) | `manage.py publish_outbox --loop` |
| `events-seed-priority` (Job, hook de Helm) | Siembra la matriz de prioridad y los modificadores. Es redundante: `seed_defaults` del initContainer ya los siembra; se conserva porque es idempotente | `manage.py seed_priority` |
| `events-access-consumer` (Deployment, **apagado**) | Consume los eventos de seguridad de Accesos | `manage.py consume_access_events` |
| `events-db` (StatefulSet + PVC) | TimescaleDB propia de Eventos | |

- Los workers y el Job usan la **misma imagen** y las mismas variables que la app. Los workers esperan (`wait-migrations`) a que las migraciones estén aplicadas antes de arrancar.
- `events-access-consumer` queda apagado porque, si el stream `ACCESS` aún no existe, el pod se reinicia en bucle. Se enciende para testing cuando Accesos publique: `--set serviceOverrides.events.backgroundWorkers.access-consumer.enabled=true`.
- Las migraciones corren como **initContainer** (la tarea acepta Job o initContainer): así cada despliegue migra antes de recibir tráfico y no hay carreras con un Job aparte.
- Al desplegar la versión con la migración `0015`, la política de recurrencia sembrada que nadie editó pasa de `WATCH_ALERT` a `CREATE_PROBLEM`. Desde ese despliegue, tres advertencias repetidas en 7 días (regla 7) crean un envío a Problemas.

## 2. Variables

El chart pone `SERVICE_NAME`, `PORT`, `DEBUG=false`, `LOG_LEVEL`, `ALLOWED_HOSTS`, `WEB_CONCURRENCY`, `TENANT_ID`, `EMPRESA_ID`, `BROKER_URL` (`nats://broker:4222`) y `EMAIL_*`. Eventos agrega, en `services/events.yaml`:

| Variable | Valor en testing | Para qué |
|---|---|---|
| `INCIDENTS_URL`, `PROBLEMS_URL` | `http://incidents:8004`, `http://problems:8005` | Destinos HTTP de las reglas 6, 7 y 9 (nombres de Service del mismo namespace) |
| `ACCESS_URL` | `http://access:8002` | Inicio de sesión de la cuenta de servicio |
| `REQUESTS_URL` | `http://requests:8003` | El código no la lee: Peticiones (reglas 5 y 8) recibe por el outbox |
| `ROUTING_DISPATCH_MODE` | `deferred` | La app solo registra; el worker `routing` entrega |
| `ROUTING_RETRY_DELAY` | `5` | Segundos entre intentos de un envío |
| `OUTBOX_TRANSPORT` | `jetstream` | Publicación en el NATS del stack |
| `EVENT_FUZZY_ENABLED` | `false` | Similitud apagada; cómo activarla en el [runbook](runbook-events.md#6-activar-la-similitud) |
| `JWT_JWKS_URL` | `http://access:8002/api/access/v1/.well-known/jwks.json` | Validación del JWT de Accesos |
| `SERVICE_ACCOUNT_EMAIL` | `events-service@local.test` | Cuenta de servicio; la contraseña sale del Secret `service-account` (sección 3) |

**Si cambias un puerto en `services/<otro>.yaml`, actualiza aquí la URL correspondiente.** El resto de variables conservan sus valores por defecto de `config/settings.py` (lista completa en el [README](../README.md#variables-de-entorno)).

## 3. Secretos

| Secret | Quién lo crea | Claves |
|---|---|---|
| `events-secret` | El chart (`secrets.create: true` en dev y testing; el aprovisionador en producción) | `SECRET_KEY`, `POSTGRES_PASSWORD` |
| `service-account` | El chart, con una contraseña aleatoria que se conserva entre despliegues; en producción se aprovisiona en privado ([`platform/deploy/secrets/README.md`](../../../platform/deploy/secrets/README.md)) | `PASSWORD` |

Accesos y Eventos comparten `service-account` (`serviceAccount: true` en los dos valores):

- El initContainer de Accesos (`seed`) crea o actualiza la cuenta `SERVICE_ACCOUNT_EMAIL`
  (`events-service@local.test`, rol agente N1) con esa contraseña.
- Eventos la usa para pedir el JWT con el que entrega a Incidencias y Problemas.
- No hay que crear nada a mano. Si las entregas fallan con `401`, revisa que los dos servicios
  usen el mismo `SERVICE_ACCOUNT_EMAIL` y reencola los envíos
  ([runbook](runbook-events.md#3-reintentar-los-envíos-a-otros-servicios)).

## 4. Verificar en testing

Con tu kubeconfig de solo lectura (`logs`, `get` y `describe` funcionan; `exec` y `port-forward` son solo de Plataforma):

```bash
kubectl -n testing get pods -l app.kubernetes.io/part-of=help-chair | grep events   # todos Running y 1/1
kubectl -n testing rollout status deploy/events
kubectl -n testing logs deploy/events -c migrate | tail         # migraciones aplicadas
kubectl -n testing logs deploy/events-outbox | tail             # sin errores de conexión al broker
kubectl -n testing logs job/events-seed-priority 2>&1 | tail -2 # "Matriz: ... celdas nuevas" (el Job se borra al terminar bien)
```

Con el ingress (el host sale de `global.tenantId` y `global.baseDomain`):

```bash
curl -i http://testing.<IP>.sslip.io/api/events/v1/events                 # 200: la lectura de eventos es anónima
curl -s http://testing.<IP>.sslip.io/api/events/v1/schema/ | head -4      # esquema OpenAPI (openapi: 3.0.3, versión 1.3.0)
```

La documentación interactiva (Swagger UI) se abre en el navegador en
`http://testing.<IP>.sslip.io/api/events/v1/docs/`. El gateway solo enruta `/api/events` a
Eventos, así que `/api/docs/` no llega al servicio.

Y la lista de comprobaciones de la tarea:

| Criterio | Comprobación |
|---|---|
| Sondas a `/health/live` y `/health/ready` | `kubectl -n testing get deploy events -o yaml \| grep -A3 Probe` |
| `requests` y `limits` declarados | `kubectl -n testing top pods \| grep events` y `kubectl -n testing describe deploy events` |
| Migraciones | Log del initContainer `migrate` |
| Servicio visible y Ready | `kubectl -n testing get pods` (1/1 Running) y `get svc events` |
| OpenAPI publicado | `curl …/api/events/v1/schema/` responde el contrato y `…/api/events/v1/docs/` muestra Swagger UI |

## 5. Imagen

La imagen debe estar en el clúster. Mientras no se publique en GHCR (#88), se carga a mano con `platform/deploy/cluster/scripts/60-load-image.sh events` (ver el runbook del clúster). Si es pública en GHCR, no hace falta nada.

## 6. Ruta de la API

El servicio responde en `/api/events/v1/` (la que publica el ingress, sin reescribir rutas) y conserva `/api/v1/` para llamadas directas. `config/schema.py` evita que el contrato OpenAPI duplique las operaciones. Las pruebas están en `tests/test_url_prefixes.py`.

## 7. Compose local

`platform/deploy/local/compose.yaml` (de Plataforma) ya corre la API y sus tres procesos:
`events-worker` (`retry_routing`), `events-publisher` (`publish_outbox`) y
`events-access-consumer`. Comparado con Helm, todavía le falta:

| Falta | Efecto en local | Mientras tanto |
|---|---|---|
| Correr `seed_defaults` al arrancar | Sin matriz, SLA ni umbral: los eventos no reciben prioridad ni vencimientos y asignar responde `422` | `podman compose -f platform/deploy/local/compose.yaml exec events python manage.py seed_defaults` |
| `EMPRESA_ID` | No se compara la empresa del JWT | Nada: en Helm sí se compara |
| `USE_REAL_KB` y `KNOWLEDGE_URL` | La regla 2 está apagada | Probarla con `make run` y esas variables en `.env` |

Este equipo no edita `platform/deploy/local/`: esos cambios se piden a Plataforma.
