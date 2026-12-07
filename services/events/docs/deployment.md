# Eventos en el stack de testing

> Valores del chart: [`platform/deploy/helm/stack/services/events.yaml`](../../../platform/deploy/helm/stack/services/events.yaml). Guía del chart: [`platform/deploy/helm/stack/README.md`](../../../platform/deploy/helm/stack/README.md). Los valores los edita este equipo; el chart base, Plataforma.

## 1. Qué corre

| Recurso | Qué es | Comando |
|---|---|---|
| `events` (Deployment) | La API (gunicorn), con las sondas `/health/live` y `/health/ready` | imagen `hc-events` |
| initContainer `migrate` | Migraciones y valores por defecto antes de arrancar la app (crea la extensión `timescaledb`; `seed_defaults` solo crea lo que falta) | `manage.py migrate --noinput && manage.py seed_defaults` |
| `events-routing` (Deployment) | Entrega las salidas pendientes a Accesos, Peticiones, Incidencias y Problemas | `manage.py retry_routing --loop --interval 5` |
| `events-outbox` (Deployment) | Publica en JetStream lo que quedó en `outbox_message` | `manage.py publish_outbox --loop` |
| `events-seed-priority` (Job, hook de Helm) | Siembra la matriz de prioridad y los modificadores; idempotente | `manage.py seed_priority` |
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
| `ACCESS_URL`, `REQUESTS_URL`, `INCIDENTS_URL`, `PROBLEMS_URL` | `http://<servicio>:<puerto>` | Destinos de las reglas 4 a 9 (nombres de Service del mismo namespace) |
| `ROUTING_DISPATCH_MODE` | `deferred` | La app solo registra; el worker `routing` entrega |
| `OUTBOX_TRANSPORT` | `jetstream` | Publicación en el NATS del stack |

**Si cambias un puerto en `services/<otro>.yaml`, actualiza aquí la URL correspondiente.** El resto de variables de `.env.example` conservan sus valores por defecto de `config/settings.py`.

## 3. Secretos

| Secret | Quién lo crea | Claves |
|---|---|---|
| `events-secret` | El chart (`secrets.create: true` en dev y testing; el aprovisionador en producción) | `SECRET_KEY`, `POSTGRES_PASSWORD` |
| `events-service-account` | **A mano**, una vez (no lo crea el chart) | `email`, `password` |

`events-service-account` es la cuenta de servicio de Eventos en Accesos: con ella obtiene el JWT para entregar a los demás servicios. Mientras no exista, los pods **arrancan** (es opcional) y la entrega a otros servicios falla y se reintenta.

```bash
kubectl -n testing create secret generic events-service-account \
  --from-literal=email='events-service@<tu-dominio>' \
  --from-literal=password="$(openssl rand -hex 24)"
```

La cuenta debe existir también en Accesos con ese correo y contraseña (la crea el equipo de Accesos). Los pods leen los Secret al arrancar: después de crearlo, `kubectl -n testing rollout restart deploy/events-routing deploy/events`.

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
curl -i http://testing.<IP>.sslip.io/api/events/v1/events -H 'X-Actor-Ref: demo'   # 200
```

Y la lista de comprobaciones de la tarea:

| Criterio | Comprobación |
|---|---|
| Sondas a `/health/live` y `/health/ready` | `kubectl -n testing get deploy events -o yaml \| grep -A3 Probe` |
| `requests` y `limits` declarados | `kubectl -n testing top pods \| grep events` y `kubectl -n testing describe deploy events` |
| Migraciones | Log del initContainer `migrate` |
| Servicio visible y Ready | `kubectl -n testing get pods` (1/1 Running) y `get svc events` |

## 5. Imagen

La imagen debe estar en el clúster. Mientras no se publique en GHCR (#88), se carga a mano con `platform/deploy/cluster/scripts/60-load-image.sh events` (ver el runbook del clúster). Si es pública en GHCR, no hace falta nada.

## 6. Ruta de la API

El servicio responde en `/api/events/v1/` (la que publica el ingress, sin reescribir rutas) y conserva `/api/v1/` para llamadas directas. `config/schema.py` evita que el contrato OpenAPI duplique las operaciones. Las pruebas están en `tests/test_url_prefixes.py`.

## 7. Compose local: falta el worker del outbox

`platform/deploy/local/compose.yaml` ya corre `events-worker` (el de `retry_routing`), pero no el publicador del outbox (`docs/outbox.md` pide que corra junto al servicio). Agrega este servicio justo después de `events-worker`, con los mismos anclajes del archivo, y comprueba con `make compose-check` y `make up`:

```yaml
  events-outbox:
    <<: *django
    image: ghcr.io/help-chair/hc-events:dev
    environment: *events-env
    command: ["python", "manage.py", "publish_outbox", "--loop"]
    healthcheck:
      disable: true
    depends_on:
      events:
        condition: service_healthy
      broker:
        condition: service_healthy
```

Sin él, en local los mensajes se acumulan en `outbox_message` (estado `PENDING`) y nadie los publica en NATS.
