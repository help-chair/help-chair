# services/events

[English summary ↓](#english-summary)

> Gestión de Eventos: recibe, deduplica, clasifica, prioriza y enruta los eventos del stack. Es el
> punto de entrada: con 9 reglas decide si un evento se queda en Eventos o pasa a Accesos,
> Peticiones, Incidencias o Problemas.

| | |
|---|---|
| **Equipo** | Equipo 1 · Gestión de Eventos |
| **Práctica ITIL v4** | Monitoring and Event Management |
| **Imagen** | `ghcr.io/help-chair/hc-events` |
| **Contrato** | [`contracts/events/openapi.yaml`](../../contracts/events/openapi.yaml) (v1.3.0) y mensajes en [`contracts/messages/`](../../contracts/messages/) |
| **Puerto** | `8001` |
| **Operación** | [Runbook](docs/runbook-events.md) |

## Qué hace y qué no

**Hace:**
- Registra eventos de sistemas (`SYSTEM`) y de usuarios (`USER`) con `POST /events`, de forma
  anónima, con el JWT de Accesos o con la clave de API de una fuente (`X-API-Key`). También
  convierte en eventos los mensajes de Accesos: logins fallidos, cuentas bloqueadas y contraseñas
  cambiadas a la fuerza.
- Deduplica: junta en un evento abierto las llegadas con la misma huella y, si se activa, las casi
  idénticas ([`docs/deduplication.md`](docs/deduplication.md)).
- Clasifica con 9 reglas ([`docs/rules.md`](docs/rules.md)) y enruta: a Incidencias y Problemas
  por HTTP, y a Accesos y Peticiones por el broker con el patrón outbox
  ([`docs/outbox.md`](docs/outbox.md)).
- Calcula la prioridad (matriz impacto × urgencia más modificadores) y el SLA al asignar.
- Lleva el ciclo de vida del evento (9 estados), el triage manual, las notificaciones de
  asignación y la auto-respuesta con la Base de Conocimiento (regla 2).
- Guarda la configuración de la empresa: servicios, matriz de prioridad, SLA, umbrales de
  recurrencia y fuentes.

**No hace:**
- No guarda usuarios ni emite tokens: valida el JWT de Accesos con su clave pública.
- No atiende incidencias, problemas ni peticiones: se los entrega a esos servicios.
- No guarda artículos de la Base de Conocimiento: los consulta por su API.
- No calcula SLA en horario laboral ni con festivos: los SLA son 24×7.
- No cierra eventos abiertos por inactividad.

## Stack

- Python 3.12, Django 5, Django REST Framework, drf-spectacular (OpenAPI) y SimpleJWT.
- TimescaleDB (PostgreSQL) en compose y Helm, con `event_occurrence` como *hypertable*. Sin
  `DATABASE_URL` usa SQLite (`db.sqlite3`).
- NATS JetStream para publicar (outbox) y para consumir los mensajes de Accesos.
- gunicorn en el contenedor; uv, ruff y pytest en desarrollo.

## Contrato mínimo de servicio

| Requisito | Estado | Dónde |
|---|---|---|
| `Dockerfile` y usuario no root | ✅ | `Dockerfile`: imagen multietapa con `USER app` |
| `GET /health/live` y `GET /health/ready` | ✅ | `core/views.py`; `ready` revisa la BD y muestra `outbox_pending` |
| Configuración solo por variables de entorno | ✅ | `config/settings.py` y [`.env.example`](.env.example) ([tabla](#variables-de-entorno)) |
| Logs en JSON | ✅ | `config/logging.py`, con `correlation_id` en cada línea |
| API documentada con OpenAPI; mensajes según `contracts/messages/` | ✅ | `make openapi` genera `contracts/events/openapi.yaml`; Swagger UI en `/api/events/v1/docs/` |
| Imagen publicada en `ghcr.io/help-chair/hc-events` | ✅ | Etapas Build y Push del `Jenkinsfile` |
| `requests`/`limits` de recursos | ✅ | `platform/deploy/helm/stack/services/events.yaml` |
| Cierre ordenado con `SIGTERM` | ✅ | gunicorn es el PID 1 (`--graceful-timeout 30`); `publish_outbox --loop` y `retry_routing --loop` terminan el pase en curso. El consumidor de Accesos confirma cada mensaje después de guardarlo, así que un corte no pierde mensajes |
| CI propio, filtrado por esta ruta | ✅ | `Jenkinsfile` (`changeset services/events/**`): Lint, Test, Integración y E2E, Build y Push |

## Cómo correrlo

### Con `make`

Desde `services/events`:

```bash
make setup     # crea .env desde .env.example e instala dependencias (uv, o venv + pip)
make seed      # migra y siembra la configuración por defecto: matriz, modificadores, SLA y umbral
make run       # migra y arranca en http://localhost:8001
make worker    # en otra terminal: entrega los envíos a Incidencias y Problemas
make help      # lista todos los comandos
```

### Sin `make` (Windows / PowerShell)

Desde `services/events`:

```powershell
cp .env.example .env
uv sync
uv run python manage.py migrate --noinput
uv run python manage.py seed_defaults            # equivalente a `make seed`
uv run python manage.py runserver 0.0.0.0:8001   # equivalente a `make run`
uv run python manage.py retry_routing --loop     # equivalente a `make worker`
uv run pytest                                    # equivalente a `make test`
```

- Sin `DATABASE_URL` se usa SQLite y no hace falta PostgreSQL. Para usar la TimescaleDB del
  compose, sigue [Base de datos (PostgreSQL + TimescaleDB)](docs/README.md#4-base-de-datos-postgresql--timescaledb).
- El `.env.example` trae `DEBUG=True`, así que no exige `SECRET_KEY`. Con `DEBUG=false` hay que
  definirla ([variables](#variables-de-entorno)).
- Para publicar el outbox hace falta un NATS: `BROKER_URL=nats://localhost:4222` y
  `uv run python manage.py publish_outbox --loop`.

### Con el stack completo (compose)

Desde la raíz del repositorio:

```bash
make up                 # construye y levanta los seis servicios, sus bases, NATS y Mailpit
make logs S=events      # sigue los logs de Eventos
make down               # detiene el stack y conserva los datos
```

- Eventos queda en `http://localhost:8001`, con sus procesos `events-worker`, `events-publisher`
  y `events-access-consumer`.
- El compose migra al arrancar, pero no siembra la configuración. Hazlo una vez con
  `podman compose -f platform/deploy/local/compose.yaml exec events python manage.py seed_defaults`
  (o `docker compose`).
- En el compose la regla 2 está apagada: no define `USE_REAL_KB` ni `KNOWLEDGE_URL`.

### Procesos y comandos de administración

Cada comando se ejecuta como `python manage.py <comando>` (con `uv run` en local).

| Comando | Para qué | Dónde corre |
|---|---|---|
| `retry_routing --loop` | Entrega los envíos a Incidencias y Problemas y cierra las encuestas vencidas de la regla 2 | `make worker`; compose `events-worker`; Helm `events-routing` |
| `publish_outbox --loop` | Publica en NATS los mensajes del outbox | Compose `events-publisher`; Helm `events-outbox` |
| `consume_access_events` | Convierte los mensajes de Accesos en eventos | Compose `events-access-consumer`; en Helm está apagado |
| `seed_defaults [--reset]` | Configuración por defecto de la empresa ([detalle](#valores-por-defecto-de-la-empresa-seed_defaults)) | `make seed`; en Helm, el initContainer de cada pod |
| `seed_priority` | Solo la matriz y los modificadores (`seed_defaults` ya lo ejecuta) | Hook de Helm |
| `seed_demo [--reset]` | Datos sintéticos para las reglas R1–R9 ([detalle](#datos-de-demostración-seed_demo)) | A mano |
| `set_occurrence_retention` | Aplica `EVENT_OCCURRENCE_RETENTION_DAYS` a la hypertable | A mano, tras cambiar la variable |
| `retry_routing --requeue-triage` | Reencola los envíos detenidos en `TRIAGE` | A mano ([runbook](docs/runbook-events.md#3-reintentar-los-envíos-a-otros-servicios)) |

## Variables de entorno

Todas se leen en `config/settings.py`. [`.env.example`](.env.example) trae valores para
desarrollo y Helm las define en `env:` de `platform/deploy/helm/stack/services/events.yaml`.
Los valores sensibles (`SECRET_KEY`, contraseñas, tokens y claves) nunca van al repositorio.

**Servicio**

| Variable | Por defecto | Para qué |
|---|---|---|
| `SECRET_KEY` | vacío | Obligatoria: sin ella el servicio no arranca, salvo con `DEBUG=true` o bajo pytest. Genera una con `python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"` |
| `DEBUG` | `false` | Modo de desarrollo. En producción, `false` |
| `ALLOWED_HOSTS` | `*` | Con `DEBUG=false` debe ser una lista explícita: vacía o con `*` el servicio no arranca |
| `DATABASE_URL` | vacío (SQLite) | `postgresql://…` para TimescaleDB |
| `LOG_LEVEL` | `INFO` | Nivel de los logs JSON |
| `SERVICE_NAME` | `events` | Campo `service` de los logs |
| `PORT` / `WEB_CONCURRENCY` | `8001` / `2` | Puerto y procesos de gunicorn (solo en el contenedor) |

**Límites de entrada**

| Variable | Por defecto | Para qué |
|---|---|---|
| `DATA_UPLOAD_MAX_MEMORY_SIZE` | `262144` (256 KiB) | Tamaño máximo del cuerpo HTTP; el gateway debe permitir al menos lo mismo |
| `EVENT_PAYLOAD_MAX_BYTES` | `65536` (64 KiB) | Tamaño máximo de `payload` |
| `EVENT_MESSAGE_MAX_LENGTH` | `10000` | Caracteres máximos de `message` |

**Autenticación** ([detalle](#autenticación-y-permisos-jwt-de-accesos))

| Variable | Por defecto | Para qué |
|---|---|---|
| `JWT_JWKS_URL` | vacío | URL del JWKS de Accesos. Usa esta o `JWT_PUBLIC_KEY`, no ambas |
| `JWT_PUBLIC_KEY` | vacío | Clave pública PEM de Accesos, con los saltos de línea escapados como `\n` |
| `JWT_ALGORITHM` | `RS256` | Solo algoritmos asimétricos (`RS*`, `PS*`, `ES*`) |
| `JWT_ISSUER` | `help-chair-access` | Emisor esperado (`iss`) |
| `EMPRESA_ID` | vacío | Empresa del stack (claim `empresa`); vacío = no se compara |

**Clasificación, recurrencia y SLA**

| Variable | Por defecto | Para qué |
|---|---|---|
| `EVENT_SEVERITY_KEY` | `severity` | Clave del `payload` donde las fuentes mandan su severidad |
| `EVENT_THRESHOLD_DEFAULT` / `EVENT_WINDOW_DAYS_DEFAULT` | `3` / `7` | N y T cuando no hay política de recurrencia (y los que siembra `seed_defaults`) |
| `EVENT_OCCURRENCE_RETENTION_DAYS` | `90` | Días que se guardan las ocurrencias (`0` = sin límite); T no puede ser mayor |
| `EVENTS_DEFAULT_ASSIGNMENT_SLA_PRIORITY` | `P3` | Prioridad del SLA global de respaldo al asignar un evento sin prioridad |

**Deduplicación por similitud** ([detalle](docs/deduplication.md#5-configuración))

| Variable | Por defecto | Para qué |
|---|---|---|
| `EVENT_FUZZY_ENABLED` | `false` | Activa la etapa 2 ([runbook](docs/runbook-events.md#6-activar-la-similitud)) |
| `EVENT_FUZZY_THRESHOLD` | `0.95` | Jaro-Winkler mínimo del texto completo |
| `EVENT_FUZZY_TOKEN_THRESHOLD` | `0.88` | Jaro-Winkler mínimo de la palabra que cambia |
| `EVENT_FUZZY_MAX_DIFF_TOKENS` | `1` | Palabras que pueden diferir |
| `EVENT_FUZZY_MIN_LENGTH` | `20` | Largo mínimo del texto para comparar |
| `EVENT_FUZZY_MAX_CANDIDATES` | `50` | Eventos abiertos que se comparan |
| `EVENT_FUZZY_TYPES` | `WARNING,INFORMATION` | Tipos en los que aplica |
| `EVENT_MASK_SHORT_NUMBERS` | `false` | Enmascara también los números cortos en la huella |

**Envíos a otros servicios**

| Variable | Por defecto | Para qué |
|---|---|---|
| `INCIDENTS_URL` / `PROBLEMS_URL` | vacío | URL base de Incidencias y Problemas |
| `ACCESS_URL` | vacío | URL de Accesos, para iniciar sesión con la cuenta de servicio |
| `SERVICE_ACCOUNT_EMAIL` / `SERVICE_ACCOUNT_PASSWORD` | vacío | Cuenta de servicio con la que Eventos llama a los destinos |
| `SERVICE_JWT` | vacío | Token fijo en lugar de la cuenta de servicio (pruebas) |
| `ROUTING_DISPATCH_MODE` | `deferred` | `deferred`: el worker entrega; `inline`: entrega al registrar (solo para depurar); `off`: no enruta |
| `ROUTING_RETRY_DELAY` | `30` | Segundos entre intentos de un envío |
| `ROUTING_MAX_ATTEMPTS` | `5` | Intentos antes de pasar a `TRIAGE` |
| `DESTINATION_TIMEOUT` / `DESTINATION_RETRIES` / `DESTINATION_BACKOFF` | `5` / `2` / `0.5` | Tiempo límite, reintentos y espera de cada llamada HTTP |

**Broker y outbox** ([detalle](#publicación-al-broker-outbox))

| Variable | Por defecto | Para qué |
|---|---|---|
| `BROKER_URL` | vacío | `nats://broker:4222` en compose y Helm |
| `BROKER_TLS_ENABLED` | vacío | `true` exige `tls://` y los archivos `BROKER_TLS_CA`, `BROKER_TLS_CERT` y `BROKER_TLS_KEY` |
| `OUTBOX_TRANSPORT` | `jetstream` | `jetstream` o `http` (plan B por REST) |
| `OUTBOX_HTTP_ROUTES` / `OUTBOX_HTTP_TOKEN` | vacío | Solo plan B: rutas por subject y token |
| `OUTBOX_STREAM` / `OUTBOX_STREAM_MAX_AGE_DAYS` | `EVENTS` / `7` | Stream de JetStream y su retención al crearlo |
| `OUTBOX_PUBLISH_TIMEOUT_SECONDS` | `5` | Tiempo límite de conexión y confirmación |
| `OUTBOX_BATCH_SIZE` | `50` | Mensajes por pase |
| `OUTBOX_MAX_ATTEMPTS` | `10` | Fallas de un mensaje antes de `FAILED` |
| `OUTBOX_BACKOFF_BASE_SECONDS` / `OUTBOX_BACKOFF_MAX_SECONDS` | `5` / `900` | Espera exponencial entre intentos |
| `OUTBOX_POLL_INTERVAL_SECONDS` | `2` | Pausa entre pases con `--loop` |

**Consumidor de Accesos** ([detalle](#consumo-de-eventos-de-accesos))

| Variable | Por defecto | Para qué |
|---|---|---|
| `ACCESS_EVENTS_STREAM` / `ACCESS_EVENTS_SUBJECT` | `ACCESS` / `access.>` | Stream y subjects que se consumen |
| `ACCESS_EVENTS_DURABLE` | `events-access-v1` | Nombre del consumidor duradero |
| `ACCESS_EVENTS_BATCH_SIZE` / `ACCESS_EVENTS_FETCH_TIMEOUT_SECONDS` | `20` / `5` | Mensajes por lectura y espera |
| `LOGIN_FAILED_THRESHOLD` / `LOGIN_FAILED_WINDOW_SECONDS` | `5` / `300` | Logins fallidos que forman una advertencia |

**Regla 2: Base de Conocimiento** ([detalle](#regla-2-auto-respuesta-con-la-base-de-conocimiento))

| Variable | Por defecto | Para qué |
|---|---|---|
| `USE_REAL_KB` | `false` | Interruptor de la regla 2 |
| `KNOWLEDGE_URL` | vacío | URL base de la Base de Conocimiento |
| `KB_TIMEOUT_SECONDS` | `2` | Tiempo límite de cada llamada |
| `KB_EASY_PRIORITIES` | `P3,P4` | Prioridades que cuentan como dificultad fácil |
| `KB_SURVEY_TIMEOUT_HOURS` | `48` | Horas antes de cerrar una encuesta sin respuesta |

## Endpoints

Las mismas rutas se publican con dos prefijos:
- `/api/events/v1`: por el gateway o ingress. Es el que usan el Frontend y los demás equipos.
- `/api/v1`: directo al servicio, dentro del clúster o en local.

Permisos: **Anónimo** no pide token; **JWT** pide un token válido de Accesos de cualquier rol;
`tickets:atender` y `empresa:configurar` son permisos del token ([detalle](#autenticación-y-permisos-jwt-de-accesos)).

| Método y ruta | Permiso | Qué hace |
|---|---|---|
| `GET /events` | Anónimo | Lista eventos. Filtros: `state`, `open`, `priority`, `event_type`, `category`, `origin`, `service_code`, `assigned_to_ref`, `created_from`, `created_to`, `search` y `ordering`; pagina con `limit`/`offset` |
| `POST /events` | Anónimo, JWT o `X-API-Key` | Registra un evento: `201` si es nuevo, `200` si se deduplicó con uno abierto |
| `GET /events/{id}` | Anónimo | Detalle de un evento |
| `PATCH /events/{id}` | `tickets:atender` | Reclasifica y asigna (triage) |
| `GET /events/{id}/transitions` | Anónimo | Estado actual y estados a los que puede pasar |
| `POST /events/{id}/transitions` | `tickets:atender` | Cambia el estado |
| `GET /events/{id}/history` | Anónimo | Historial del evento, del cambio más reciente al primero |
| `POST /events/{id}/kb-survey` | JWT de quien reportó | Responde la encuesta de la regla 2 |
| `GET /events/notifications` | JWT | Notificaciones del usuario del token |
| `PATCH /events/notifications/{id}` | JWT | Marca como leída una notificación propia |
| `GET /services`, `GET /services/{id}` | JWT | Catálogo de servicios |
| `POST /services`; `PUT`, `PATCH`, `DELETE /services/{id}` | `empresa:configurar` | Crea, reemplaza, modifica o elimina un servicio (`409` si está en uso) |
| `GET /priority-matrix` | JWT | Las 9 celdas de la matriz impacto × urgencia |
| `PUT /priority-matrix/{impact}/{urgency}` | `empresa:configurar` | Cambia la prioridad base de una celda |
| `GET /sla-policies`, `GET /sla-policies/{id}` | JWT | Políticas de SLA |
| `POST /sla-policies`; `PATCH`, `DELETE /sla-policies/{id}` | `empresa:configurar` | Crea, modifica o elimina una política de SLA |
| `GET /recurrence-policies`, `GET /recurrence-policies/{id}` | JWT | Umbrales de recurrencia (N y T) |
| `POST /recurrence-policies`; `PATCH`, `DELETE /recurrence-policies/{id}` | `empresa:configurar` | Crea, modifica o elimina un umbral ([runbook](docs/runbook-events.md#5-ajustar-umbrales)) |
| `GET /sources`, `GET /sources/{id}` | JWT | Fuentes de eventos (nunca devuelve la clave) |
| `POST /sources`; `PATCH`, `DELETE /sources/{id}` | `empresa:configurar` | Crea una fuente (la respuesta trae su clave, una sola vez), cambia su nombre o si está activa, o la elimina (`409 source_in_use` si tiene eventos) |
| `POST /sources/{id}/rotate-key` | `empresa:configurar` | Genera una clave nueva; la anterior deja de servir (`409` si la fuente no usa clave) |

Rutas del servicio fuera de la API:

| Ruta | Qué es |
|---|---|
| `GET /health/live` | Liveness: el proceso responde (`{"status": "ok"}`) |
| `GET /health/ready` | Readiness: hace `SELECT 1` en la BD y muestra `outbox_pending`; `503` si la BD no responde |
| `/api/events/v1/docs/` y `/api/events/v1/schema/` | Swagger UI y esquema OpenAPI, por el gateway |
| `/api/docs/` y `/api/schema/` | Lo mismo, solo con acceso directo al servicio |
| `/admin/` | Admin de Django; el ingress no lo expone |

- **Cabecera `Location`.** Los `POST` que crean (`/events`, `/services`, `/sla-policies`,
  `/recurrence-policies` y `/sources`) responden `201` con `Location`, que apunta al recurso
  nuevo con el mismo prefijo por el que llegó la petición.
- **Errores.** Siguen el esquema `Error` del contrato (`{code, detail, fields}`); los de
  validación responden `422` con el detalle por campo en `fields`.
- **Listados.** Los eventos, el historial y los servicios se paginan con `limit` y `offset`. La
  matriz, las políticas, las fuentes y las notificaciones se devuelven completas.

### Ingesta con clave de API (`X-API-Key`)

Un sistema externo (un webhook o un servicio) se registra en `/sources` con tipo `WEBHOOK` o
`SERVICE`. La respuesta trae su clave en claro **una sola vez**; Eventos solo guarda el hash. Las
fuentes `USER_FORM` e `INTERNAL` no usan clave (`api_key: null`).

```bash
curl -X POST "$EV/events" -H "X-API-Key: <clave>" -H 'Content-Type: application/json' \
  -d '{"origin": "SYSTEM", "title": "Disco lleno", "message": "El disco del nodo 3 está al 95 %"}'
```

- El evento queda con la fuente de la clave y debe tener `origin = SYSTEM`. Si trae
  `source_name`, debe ser el de esa fuente; si no, responde `422`.
- Una clave inválida o de una fuente inactiva responde `401`. Mandar JWT y clave en la misma
  petición también.
- Una fuente que tiene clave ya no se acepta solo por `source_name` (`422`): así nadie se hace
  pasar por ella.
- Sin la cabecera, el registro funciona como siempre. Las fuentes que existían sin clave se
  siguen aceptando por `source_name` hasta que se les genera una con `rotate-key`.
- Un evento registrado con clave no tiene reportero: lo identifica su fuente.

### Documentación OpenAPI

El esquema que sirve el servicio es el mismo que [`contracts/events/openapi.yaml`](../../contracts/events/openapi.yaml)
(versión 1.3.0). `make openapi` lo regenera, y `tests/test_contracts.py` y
`tests/test_url_prefixes.py` vigilan que coincidan.

| Ambiente | Swagger UI | Esquema |
|---|---|---|
| Local | `http://localhost:8001/api/events/v1/docs/` | `http://localhost:8001/api/events/v1/schema/` |
| Testing | `https://<host>/api/events/v1/docs/` | `https://<host>/api/events/v1/schema/` |

- El esquema responde en YAML, o en JSON con `Accept: application/json`.
- Swagger UI descarga sus archivos de un CDN público, así que el navegador necesita salida a
  internet.
- El gateway solo enruta `/api/events` a Eventos: por eso, en testing, la documentación está bajo
  `/api/events/v1/` y no en `/api/docs/`.

## Pruebas

| Tipo | Comando (desde `services/events`) | Qué necesita | Qué cubre |
|---|---|---|---|
| Unitarias, API y contrato | `make test` (`uv run pytest`) | Nada: usa SQLite | Reglas, deduplicación, prioridad, ciclo de vida, configuración, fuentes, permisos, outbox y el contrato (`test_contracts.py`, `test_openapi_*`, `test_schemathesis_contract.py`, `test_location_header.py` y `test_url_prefixes.py`). Exige cobertura de al menos 60 % |
| Las mismas, sobre TimescaleDB | `DATABASE_URL=postgresql://events:events@127.0.0.1:5441/events make test` | `events-db` del compose | Además la hypertable, la retención y la concurrencia de la deduplicación, que en SQLite se saltan. Así corre la etapa Test de Jenkins, con una base efímera |
| Estilo | `make lint` | — | `ruff check` y `ruff format --check` |
| Dependencias | `make audit` | Red | `pip-audit` en modo estricto ([detalle](#auditoría-de-dependencias)) |
| Contrato publicado | `make openapi` y `make contracts-check` | Para no cambiar los límites de los enteros, `DATABASE_URL` de PostgreSQL | Regenera y valida `contracts/events/openapi.yaml` |
| JetStream | `NATS_TEST_URL=nats://127.0.0.1:4222 uv run pytest tests/test_outbox_jetstream.py` | Un NATS con JetStream | Publicación real y deduplicación por `Nats-Msg-Id` |
| E2E de las 9 reglas | `make test-e2e` | `make up` y `seed_defaults` | Una prueba por regla contra los servicios reales |
| Integración | `make test-integration` | `make up` | Todas las pruebas marcadas `integration`, incluida `test_kb_real.py` |
| Integración en CI | `bash scripts/ci-integration.sh` | Compose y los puertos del stack libres | Las anteriores, el smoke y JetStream en un compose efímero ([detalle](#integración-y-e2e-scriptsci-integrationsh)) |
| Smoke | `make smoke` (`EVENTS_URL`, `SMOKE_TOKEN` opcional) o `make smoke-k8s` (`SMOKE_NAMESPACE`) | El servicio levantado | `/health/ready` y el registro de un evento de ejemplo |
| Carga | `k6 run tests/load/events_load.js` | k6 y PostgreSQL | 50 usuarios virtuales durante 2 minutos ([detalle](#prueba-de-carga-k6)) |

La cobertura de la regresión final fue de 93.18 % sobre TimescaleDB.

## Documentación

| Documento | Contenido |
|---|---|
| [`docs/runbook-events.md`](docs/runbook-events.md) | Operación: dónde mirar primero, reintentos, duplicados, umbrales y similitud |
| [`docs/rules.md`](docs/rules.md) | Las 9 reglas y la equivalencia de nombres entre español, el código y la API |
| [`docs/README.md`](docs/README.md) | Modelo de datos (diagrama ER, diccionario y enumeraciones), prioridad, verificación local y mock con Prism |
| [`docs/deduplication.md`](docs/deduplication.md) | Huella, similitud, ventana T y concurrencia |
| [`docs/outbox.md`](docs/outbox.md) | Publicación al broker, garantías y plan B por REST |
| [`docs/deployment.md`](docs/deployment.md) | Qué corre en Kubernetes y cómo verificarlo en testing |

## Reglas del monorepo

Trabaja **solo dentro de esta carpeta**. Si necesitas tocar otra, abre un PR separado o coordínate
con sus dueños. Guía: [`CONTRIBUTING.md`](../../CONTRIBUTING.md).

---

## Detalle por tema

### Correlación y monitoreo

El servicio acepta un `X-Correlation-ID` con formato UUID; si falta o no es válido, genera un UUID4.
El identificador se devuelve en la respuesta, se incluye en los logs JSON y se propaga al sobre
de los mensajes del outbox. `/health/ready` expone `outbox_pending`; si no se puede consultar el
contador, devuelve `null` sin degradar la salud mientras la base de datos esté disponible.
Si un navegador debe leer la cabecera entre orígenes, Plataforma debe exponerla mediante CORS.

### Auditoría de dependencias

Ejecuta `make audit` desde `services/events` para auditar el conjunto fijado de dependencias de
ejecución y desarrollo (`requirements-dev.txt`) con `pip-audit`. El comando usa modo estricto,
no ignora vulnerabilidades y devuelve un código distinto de cero si encuentra vulnerabilidades
conocidas o no puede completar la auditoría.

Si no tienes `make`, ejecuta el equivalente con `uv`:

```bash
uv run pip-audit --strict -r requirements-dev.txt
```

`pip-audit` forma parte del grupo de desarrollo y sus versiones se mantienen sincronizadas en
`uv.lock` y `requirements-dev.txt`.


### Autenticación y permisos (JWT de Accesos)

Eventos no tiene tabla de usuarios: identifica a quien llama con el JWT que emite Accesos y lo
valida por su cuenta con la clave pública, sin llamar a Accesos en cada petición. El historial
y la huella de auditoría guardan el `sub` del token, y ninguna cabecera puede reemplazarlo: la
cabecera temporal `X-Actor-Ref` y su interruptor `ALLOW_ACTOR_HEADER` se retiraron porque
cualquiera podía falsificarlos.

**Cómo se valida el token.** `EventsJWTAuthentication` (`events/authentication.py`) lee
`Authorization: Bearer <jwt>` y rechaza el token si falla cualquiera de estas comprobaciones:

1. **Firma**, con la clave pública de Accesos (`JWT_PUBLIC_KEY` o `JWT_JWKS_URL`) y el algoritmo
   de `JWT_ALGORITHM`. El token debe declarar exactamente ese algoritmo: uno sin firma
   (`alg: none`) o firmado con HS256 usando la clave pública como secreto no pasa.
2. **Vencimiento** (`exp`) y **emisor** (`iss` igual a `JWT_ISSUER`).
3. **Claims de Accesos:** `sub` (texto de hasta 64 caracteres), `empresa`, `rol`, `permisos`
   (lista de textos) y `token_type = access`. Un token de refresco no sirve.
4. **Empresa del stack:** si `EMPRESA_ID` tiene valor, el claim `empresa` debe coincidir. Vacío
   = no se compara.

Cambiar cualquier parte del contenido del token (rol, permisos, `sub` o vencimiento) invalida la
firma, así que no se puede escalar de rol editando el JWT.

**Qué expone la petición.** Con un token válido, `request.user` es un `AccessTokenUser` y
`request.auth` conserva los claims:

| Atributo | Claim | Ejemplo |
|---|---|---|
| `request.user.id` | `sub` | `"3f9a…"` |
| `request.user.role` | `rol` | `"agente_n1"` |
| `request.user.company` | `empresa` | `"empresa-demo"` |
| `request.user.permissions` | `permisos` | `{"tickets:ver", "tickets:atender"}` |

`get_actor_ref(request)` (`events/actors.py`) devuelve `request.user.id`, o vacío si la petición
es anónima. Es el valor que se guarda en `event_history.actor_ref` y en
`created_by_ref`/`updated_by_ref`.

**Quién puede hacer qué.** Se pregunta por permiso y no por rol, como pide la guía de Accesos
(`services/access/docs/validar-el-token.md`); hoy solo el rol `administrador` tiene
`empresa:configurar`.

| Operación | Requisito |
|---|---|
| `GET /events`, `GET /events/{id}`, `GET /events/{id}/history`, `GET /events/{id}/transitions` | Ninguno (anónimo) |
| `POST /events` | Anónimo, JWT válido o clave de API de una fuente (`X-API-Key`, [detalle](#ingesta-con-clave-de-api-x-api-key)); un Bearer o una clave inválidos responden `401` |
| `PATCH /events/{id}`, `POST /events/{id}/transitions` | JWT con `tickets:atender` |
| `GET /events/notifications`, `PATCH /events/notifications/{id}` | JWT de cualquier rol (solo las notificaciones propias) |
| `POST /events/{id}/kb-survey` | JWT de quien reportó el evento |
| Lecturas de `/services`, `/priority-matrix`, `/sla-policies`, `/recurrence-policies` y `/sources` | JWT de cualquier rol |
| Escrituras de esas mismas rutas, incluido `POST /sources/{id}/rotate-key` | JWT con `empresa:configurar` |

**Respuestas de error.** Siguen el esquema `Error` del contrato (`{code, detail}`):

| Código | `code` | Cuándo |
|---|---|---|
| `401` | `not_authenticated` | Falta el JWT en una operación que lo exige |
| `401` | `token_not_valid` | El JWT no pasa la validación: firma, algoritmo, vencimiento, emisor, claims o empresa |
| `401` | `authentication_failed` | En `POST /events`, `Authorization` no usa el esquema Bearer |
| `401` | `invalid_api_key` | En `POST /events`, la clave de `X-API-Key` no existe o su fuente está inactiva |
| `401` | `ambiguous_credentials` | En `POST /events`, llegan JWT y clave de API a la vez |
| `403` | `permission_denied` | El JWT es válido pero no trae el permiso requerido |

```json
{"code": "permission_denied", "detail": "Se requiere el permiso empresa:configurar."}
```

| Variable | Por defecto | Para qué |
|---|---|---|
| `JWT_PUBLIC_KEY` | vacío | Clave pública PEM de Accesos, con los saltos de línea escapados como `\n` |
| `JWT_JWKS_URL` | vacío | URL del JWKS de Accesos; compose y Helm usan `http://access:8002/api/access/v1/.well-known/jwks.json`. Configura esta o `JWT_PUBLIC_KEY`, no ambas |
| `JWT_ALGORITHM` | `RS256` | Algoritmo acordado con Accesos. Solo asimétricos (`RS256/384/512`, `PS256/384/512`, `ES256/384/512`); con otro valor el servicio no arranca |
| `JWT_ISSUER` | `help-chair-access` | Emisor esperado (`iss`) |
| `EMPRESA_ID` | vacío | Empresa del stack (claim `empresa`). Helm la inyecta desde `global.tenantId` |

`JWT_ALGORITHM` no acepta HS256, HS384 ni HS512 porque con un algoritmo simétrico la clave de
verificación también firma: como la clave pública de Accesos no es secreta, cualquiera podría
fabricar tokens válidos.

**Pruebas.**

- `tests/test_authentication.py`: tokens válidos, vencidos, firmados con otra llave, manipulados
  (rol, `sub` y vencimiento), sin firma, HS256 con la clave pública, de otro emisor, de
  refresco, sin empresa o de otra empresa. También cubre la lectura de la configuración por rol,
  el `403` de escritura sin `empresa:configurar`, que la cabecera `X-Actor-Ref` se ignora y la
  lectura de `JWT_ALGORITHM` y `EMPRESA_ID` desde el entorno.
- `tests/test_configuration_api.py`, `tests/test_lifecycle_api.py` y
  `tests/test_triage_notifications.py`: permisos por operación. Las pruebas del ciclo de vida
  envían una cabecera `X-Actor-Ref` falsa y el historial conserva el `sub` del token.
- Los tokens de prueba se firman con una llave RSA nueva en cada prueba (fixture `jwt_tokens` de
  `tests/conftest.py`), con `empresa = empresa-test`.

**Dependencias y límites.**

- Leer la configuración requiere sesión. El panel de servicios y matriz del Frontend ya envía el
  Bearer de la sesión.
- El compose local no le pasa `EMPRESA_ID` a Eventos, así que en local la empresa no se compara.
  Para compararla, Plataforma debe agregar la variable al servicio `events` del compose.
- Si el JWKS de Accesos no responde, los tokens se rechazan con `401` (`token_not_valid`).

**Código:** `events/authentication.py` (validación, `AccessTokenUser` y los permisos
`CanAttendTickets` y `CanConfigureCompany`), `events/actors.py` (actor del historial),
`events/views/configuration.py` (permisos de la configuración), `config/settings.py`
(`JWT_ALGORITHM`, `EMPRESA_ID` y `SIMPLE_JWT`) y `contracts/events/openapi.yaml` (seguridad por
operación).

### Triage manual, SLA y notificaciones

El triage manual se hace sobre el evento original: `PATCH /events/{id}` requiere
`tickets:atender`, y al pasar a `ASSIGNED` debe existir responsable o grupo. La transición
alternativa `POST /events/{id}/transitions` aplica la misma validación. Ambos flujos calculan
el SLA desde `first_seen_at` en minutos corridos; por eso una fecha objetivo puede estar
vencida si el evento permaneció mucho tiempo en triage. Si no hay una política aplicable ni
la política global de respaldo, toda la operación se revierte. Las políticas globales P1–P4
las crea `make seed` (ver [Valores por defecto de la empresa](#valores-por-defecto-de-la-empresa-seed_defaults)).

Al asignar o cambiar responsable estando `ASSIGNED`, se guarda una notificación in-app con
el estado y las fechas SLA. Solo el `sub` destinatario puede consultarla o marcarla como
leída. Si el evento no tiene `reporter_ref`, se conserva una notificación de auditoría sin
destinatario visible.

Para R9, Eventos conserva el mensaje contractual `event.state_changed`. La sincronización
de clasificación y responsable con el incidente remoto requiere una futura extensión de
`contracts/messages/` y un consumidor de Incidencias; esta feature no modifica ese contrato.

### Valores por defecto de la empresa (`seed_defaults`)

Un stack nuevo nace con la base vacía: sin matriz de prioridad, SLA ni umbral, el registro de
eventos no calcula prioridad ni vencimientos y la asignación falla con `422`. El comando
`manage.py seed_defaults` siembra la configuración inicial de la empresa para que el stack
funcione desde el primer evento.

**Qué siembra.**

| Configuración | Filas | Valores |
|---|---|---|
| Matriz impacto × urgencia (`priority_matrix`) | 9 | La tabla de [Prioridad de eventos](docs/README.md#prioridad-de-eventos) |
| Modificadores de prioridad (`priority_modifier`) | 3 | `servicio-critico` (+1), `servicio-baja-importancia` (−1) y `recurrencia-10` (+1) |
| SLA globales (`sla_policy`, sin servicio) | 4 | Respuesta / resolución, 24×7: P1 15 min / 4 h · P2 30 min / 8 h · P3 2 h / 24 h · P4 8 h / 72 h |
| Umbral de recurrencia (`recurrence_policy`) | 1 | `WARNING` sin categoría ni servicio: `EVENT_THRESHOLD_DEFAULT` veces en `EVENT_WINDOW_DAYS_DEFAULT` días (3 en 7), acción `CREATE_PROBLEM` (la regla 7 envía el patrón a Problemas) |

La matriz y los modificadores los siembra el `seed_priority` existente, que `seed_defaults`
ejecuta primero; `seed_priority` sigue disponible por separado. Los valores viven en
`events/priority_defaults.py` (`DEFAULT_MATRIX` y `DEFAULT_SLA_MINUTES`) y en
`seed_priority.py` (`DEFAULT_MODIFIERS`). El umbral toma las mismas variables que usa la regla 3
cuando no hay política, así que sembrarlo no cambia el comportamiento: deja una fila que la
empresa puede editar con `/recurrence-policies` o desde `/admin/`.

Antes el umbral se sembraba con `WATCH_ALERT`, que solo vigila y alerta, así que en un stack
sembrado la regla 7 nunca enviaba a Problemas. La migración
`0015_recurrence_seed_create_problem` pasa esa fila a `CREATE_PROBLEM` al desplegar, solo si
nadie la editó: la creó el sistema y su última escritura también es del sistema (`--reset`), o
no tiene editor y no cambió desde que se creó. Lo que la empresa configuró, por la API o en
`/admin/`, se respeta.

**Idempotencia y `--reset`.**

- Sin opciones, solo crea lo que falta. Si la empresa editó un valor sembrado, se respeta; si
  borró una fila sembrada, se vuelve a crear. Si ya existe una política de `WARNING` sin
  categoría ni servicio, no se crea otra.
- `--reset` regresa a sus valores iniciales las filas que siembra el comando: las 9 celdas, los
  3 modificadores, los 4 SLA globales y el umbral de `WARNING` (los modificadores y el umbral
  vuelven a quedar activos). No borra lo que la empresa agregó: SLA por servicio,
  modificadores o políticas de recurrencia propias.
- Todo corre en una sola transacción: si algo falla, no queda una siembra a medias.
- Las filas sembradas quedan con `created_by_ref = system`, y con `updated_by_ref = system`
  cuando se usa `--reset`.

**Cuándo se ejecuta.**

```powershell
uv run python manage.py seed_defaults           # crea lo que falta
uv run python manage.py seed_defaults --reset   # vuelve a los valores iniciales
```

| Entorno | Cómo |
|---|---|
| Local | `make seed`, que corre `migrate` y después `seed_defaults` |
| Helm (cada stack) | El initContainer `migrate` corre `migrate --noinput && seed_defaults` cada vez que arranca un pod (`initCommand` en `platform/deploy/helm/stack/services/events.yaml`) |
| Compose local | Pendiente de Plataforma: agregar `seed_defaults` al comando del servicio `events` en `platform/deploy/local/compose.yaml`. Mientras tanto, corre `make seed` o el comando a mano |
| Integración y E2E | `scripts/ci-integration.sh` lo corre en el contenedor `events` después de levantar el stack |

El comando informa cuántas filas creó. En un stack vacío y en las ejecuciones siguientes:

```text
Matriz: 9 celdas nuevas de 9. Modificadores: 3 nuevos de 3.
SLA: 4 políticas nuevas de 4. Umbral: 1 política nueva de 1.

Matriz: 0 celdas nuevas de 9. Modificadores: 0 nuevos de 3.
SLA: 0 políticas nuevas de 4. Umbral: 0 política nueva de 1.
```

**Pruebas.**

- `tests/test_seed_defaults.py`: siembra completa en un stack vacío, varias ejecuciones sin
  duplicar, respeto de lo que la empresa editó, recreación de lo que falta, política de
  `WARNING` previa, umbral tomado de la configuración, `--reset` (restablece lo sembrado y
  conserva lo agregado), un evento nuevo que ya recibe prioridad y vencimientos, tres
  advertencias repetidas que llegan a Problemas después de sembrar, y que `make seed` llama al
  comando.
- `tests/test_recurrence_seed_migration.py`: la migración `0015` cambia solo la política
  sembrada sin editar o restablecida con `--reset`; conserva la editada por la API o en
  `/admin/`, la creada por la empresa y las de categoría o servicio.
- `tests/test_priority.py` sigue cubriendo `seed_priority`.

**Dependencias y límites.**

- `--reset` nunca corre en automático: el initContainer solo crea lo que falta, así que un
  despliegue no pisa la configuración de la empresa.
- Una vez sembrado, el umbral de las advertencias sale de esa fila y no de las variables.
  Cambiar `EVENT_THRESHOLD_DEFAULT` o `EVENT_WINDOW_DAYS_DEFAULT` después no la modifica: usa
  `--reset` o edítala con `/recurrence-policies` o en `/admin/`. Para los demás tipos sigue aplicando el valor de las
  variables.
- Los SLA sembrados son 24×7; el horario laboral y los festivos (opcional de la fase 4) no están
  implementados.

**Código:** `events/management/commands/seed_defaults.py` (comando),
`events/management/commands/seed_priority.py` (matriz y modificadores),
`events/priority_defaults.py` (valores por defecto), `Makefile` (`make seed`) y
`platform/deploy/helm/stack/services/events.yaml` (`initCommand`).

### Datos de demostración (`seed_demo`)

Después de aplicar las migraciones, ejecuta desde `services/events`:

```powershell
uv run python manage.py seed_demo
uv run python manage.py seed_demo --reset
```

`seed_demo` primero ejecuta `seed_defaults` sin `--reset`, y luego crea los servicios
`demo-platform-core` y `demo-collaboration`, sus SLA por prioridad, las fuentes sintéticas y
los eventos para las reglas R1–R9. El caso R3/R7 registra tres ocurrencias con la misma huella
dentro de siete días: las primeras dos quedan bajo el umbral y la tercera genera la alerta y se
clasifica para Problemas. R2 utiliza una KB local sintética en memoria, por lo que la ejecución
del seed no requiere credenciales ni llama a otro servicio. No se publican mensajes del outbox:
quedan disponibles para inspección o publicación explícita.

El comando es idempotente: claves de ingesta reservadas identifican cada ejemplo y las
ejecuciones posteriores reutilizan eventos y ocurrencias sin modificar timestamps ni datos
ajenos. La salida informa los elementos creados y reutilizados. `--reset` elimina únicamente
eventos y registros dependientes identificados por esas claves, restaura los servicios, SLA,
fuentes y política de recurrencia reservados al demo y los vuelve a sembrar. No borra registros
ajenos ni restablece los valores globales o la configuración que la empresa haya editado.

Los ejemplos son sintéticos y no deben usarse como datos operativos de producción. Guion
reproducible de aceptación: [`docs/reports/uat-events.md`](../../docs/reports/uat-events.md).

### Prueba de carga k6

Ejecuta la carga únicamente contra un entorno de prueba con PostgreSQL, después de migrar y
sembrar los datos demo. Desde `services/events`, define un `RUN_ID` nuevo en cada ejecución:

```powershell
uv run python manage.py migrate --noinput
uv run python manage.py seed_demo
$env:BASE_URL = "http://127.0.0.1:8001/api/v1"
$env:RUN_ID = "load-$(Get-Date -Format yyyyMMddHHmmss)-$([guid]::NewGuid().ToString('N').Substring(0,8))"
# Opcional: $env:AUTH_TOKEN = "<JWT de testing>"
k6 run tests/load/events_load.js
$summary = Get-Content ".\load-summary-$env:RUN_ID.json" -Raw | ConvertFrom-Json
$accepted = $summary.accepted_registration_posts
psql $env:DATABASE_URL -v "run_id=$env:RUN_ID" -v "accepted_posts=$accepted" `
  -f tests/load/reconcile_events_load.sql
```

El escenario mantiene 50 VUs durante 2 minutos y distribuye las iteraciones en 80 % de
registros repetidos y 20 % de listados. El reporte, la consulta de reconciliación y los límites
de seguridad están en [`docs/reports/load-events.md`](../../docs/reports/load-events.md).

### Integración y E2E (`scripts/ci-integration.sh`)

`make test` (unitarias, API y contrato) corre en la etapa **Test** de Jenkins. Las pruebas que
necesitan los servicios reales corren en la etapa **Integración y E2E** con
`scripts/ci-integration.sh`, que:

1. Levanta un compose efímero con `platform/deploy/local/compose.yaml`: Eventos (API, workers y
   publicador), Accesos, Peticiones, Incidencias, Problemas, Base de Conocimiento, sus bases,
   NATS y Mailpit. Usa un nombre de proyecto único y claves aleatorias que no se guardan.
2. Espera `/health/ready` de los seis servicios y corre `seed_defaults`, como Helm.
3. Corre las pruebas marcadas `integration` (`tests/test_rules_e2e.py`, una por regla, y
   `tests/test_kb_real.py`), `scripts/smoke.py` y `tests/test_outbox_jetstream.py`. Esta última
   usa un NATS desechable aparte para no chocar con el stream `EVENTS` del stack.
4. Deja los reportes JUnit y los logs, incluido el del compose, en
   `.ci-reports/events/integration/`, y siempre borra el stack con sus volúmenes.

| Aspecto | Valor |
|---|---|
| Cuándo corre en Jenkins | En `develop`, en las etiquetas y con el parámetro `RUN_INTEGRATION`; no en los PR. Va después de Test, así que si falla no se publica la imagen |
| Requisitos del agente | `uv` y Compose (`podman compose` o `docker compose`). Si falta Compose, la etapa falla con un mensaje claro |
| Puertos libres | 8001–8006, 5441–5446, 4222, 8222, 8025 y 1025, porque el compose los publica fijos |
| Variables opcionales | `CI_CONTAINER` (`podman` o `docker`), `CI_COMPOSE` (comando de Compose), `CI_READY_TIMEOUT` (segundos; 600 por defecto) y `CI_REPORTS_DIR` |
| Duración | Unos 2 minutos con las imágenes en caché |

En este stack se saltan dos pruebas, cada una con su motivo: el E2E de la regla 2 y la de la
solución publicada de `test_kb_real.py`. El compose no activa la regla 2 y la Base de
Conocimiento arranca sin artículos. Para correrlas, levanta Eventos con `USE_REAL_KB=true` y
`KNOWLEDGE_URL`, publica un artículo visible para usuarios finales y pasa a las pruebas
`USE_REAL_KB=true`, `KB_USER_JWT` (token de un usuario final) y `KB_QUERY` (título del
artículo).

En local, con el stack de desarrollo detenido porque comparte los puertos:

```bash
bash services/events/scripts/ci-integration.sh            # Linux y macOS
bash -o igncr services/events/scripts/ci-integration.sh   # Git Bash (copia de trabajo con CRLF)
```

Contra un stack ya levantado con `make up`, desde `services/events`: `make test-e2e` corre solo
las reglas y `make test-integration`, todas las pruebas `integration`.

### Publicación al broker (outbox)

Los demás servicios se enteran de los cambios de Eventos **sin acoplarse ni perder mensajes** gracias al patrón *outbox*, en dos pasos:

1. **Escritura:** al registrar un evento o cambiar su estado, `events/outbox/messages.py` guarda el mensaje en la tabla `outbox_message` dentro de la **misma transacción**. Si el cambio se revierte, el mensaje también.
2. **Publicación:** `manage.py publish_outbox` lee los mensajes pendientes, los envuelve en el sobre común (`contracts/messages/event-envelope.json`) y los publica en NATS JetStream (`events/outbox/jetstream.py`), con reintentos.

| Mensaje | Subject | Cuándo se escribe |
|---|---|---|
| `event.state_changed` | `events.state_changed` | Alta del evento (`from_state` nulo → `NEW`) y cada transición, incluidas la asignación y el cierre automático de la regla 1 |
| `event.routed` | `events.routed.<destino>` | Envíos de las reglas 4 (`access`), 5 y 8 (`requests`) |
| `event.threshold_reached` | `events.threshold_reached` | Cruce ascendente del umbral de recurrencia de una advertencia (regla 3) |

- **Stream:** `EVENTS` con los subjects `events.>`; el publicador lo crea si no existe.
- **Payload de umbral:** `event_id`, `occurrence_count`, `threshold_count`, `window_days` y
  `policy` (`policy:<id>` o `default`). Solo se encola al cruzar el umbral; si la ventana móvil
  cae bajo el umbral y luego vuelve a cruzarlo, se encola otro mensaje.
- **Idempotencia:** el `id` del sobre es el de `outbox_message` y viaja en la cabecera
  `Nats-Msg-Id`. La entrega es al menos una vez: JetStream puede deduplicar reintentos y todos
  los consumidores (Incidencias, Problemas, Frontend y Plataforma) deben deduplicar por el `id`
  del sobre.
- **Broker caído:** los mensajes quedan `PENDING` y salen en el siguiente pase, en el mismo orden. Una caída nunca los marca como `FAILED`.
- **Mensaje inválido:** se reintenta con espera exponencial (5 s, 10 s, 20 s… hasta 15 min) y, al llegar a `OUTBOX_MAX_ATTEMPTS`, pasa a `FAILED`. Se revisa y se reintenta desde `/admin/` (*Outbox messages*) o con el shell ([runbook](docs/runbook-events.md#2-reintentar-el-outbox)).
- **Registro de errores:** logs JSON (`outbox_broker_unavailable`, `outbox_publish_retry`, `outbox_message_failed`) y el campo `last_error`. Los logs ahora incluyen los campos `extra` (`config/logging.py`).
- **Plan B (REST):** con `OUTBOX_TRANSPORT=http`, el mismo sobre se entrega por `POST` a las URL de `OUTBOX_HTTP_ROUTES`, con la cabecera `Idempotency-Key` y los mismos reintentos (`events/outbox/http.py`).
- **Migraciones:** `0004_outbox_message` crea la tabla y además une las dos `0003` (`priority_modifier` y `recurrence_policy`), que estaban en conflicto.

**Ejecutar el publicador:**

```powershell
uv run python manage.py publish_outbox           # un pase: publica lo pendiente y termina
uv run python manage.py publish_outbox --loop    # worker continuo; termina con SIGTERM
```

| Variable | Por defecto | Para qué |
|---|---|---|
| `BROKER_URL` | vacío | `nats://broker:4222` en compose y Helm; en local, `nats://localhost:4222` |
| `OUTBOX_TRANSPORT` | `jetstream` | `jetstream` o `http` (plan B) |
| `OUTBOX_BATCH_SIZE` | `50` | Mensajes por pase |
| `OUTBOX_MAX_ATTEMPTS` | `10` | Intentos antes de marcar `FAILED` |

- Las demás variables (`OUTBOX_STREAM`, tiempos de espera y rutas del plan B) están en `.env.example`.
- Pruebas: `tests/test_outbox.py`, `tests/test_outbox_relay.py`, `tests/test_outbox_http.py` y `tests/test_outbox_jetstream.py`. Esta última necesita un NATS real (`NATS_TEST_URL=nats://127.0.0.1:4222`); sin él se salta.
- El worker (`publish_outbox --loop`) corre como `events-publisher` en el compose y como `events-outbox` en Helm.
- Detalle completo (garantías, plan B y qué debe ofrecer cada receptor REST): [`docs/outbox.md`](docs/outbox.md).
- Cómo reintentar los `FAILED` y diagnosticar el broker: [runbook](docs/runbook-events.md#2-reintentar-el-outbox).

### Consumo de eventos de Accesos

Tanto el consumidor de Accesos como el publicador JetStream admiten TLS mutuo opcional.
`BROKER_TLS_ENABLED=true` exige `BROKER_URL` con `tls://` y hostname del certificado.
`BROKER_TLS_CA`, `BROKER_TLS_CERT` y `BROKER_TLS_KEY` indican archivos absolutos montados
en ejecución: CA de confianza, certificado del cliente y clave privada sin contraseña
interactiva. Se verifica servidor y hostname, con TLS 1.2 o superior y handshake TLS antes
de NATS. Una configuración inválida impide conectar sin fallback. Ausente o `false`
conserva el transporte previo; `tls://` exige habilitación explícita. Inyectar valores
desde el entorno real; no guardar contenidos en Git, imágenes, logs o argumentos de build.

`manage.py consume_access_events` consume de forma durable el stream JetStream configurado en
`ACCESS_EVENTS_STREAM` (por defecto `ACCESS`) con subject `access.>`. La infraestructura debe
provisionar ese stream y conservar los mensajes hasta su confirmación. Ejecuta el consumidor
como proceso worker independiente:

```powershell
uv run python manage.py consume_access_events
```

El consumidor confirma un mensaje después de registrarlo en la base de datos. El `id` del sobre
se guarda con restricción única para que las redeliveries no vuelvan a contar como intentos. Los
fallos se agrupan por identificador e IP; por defecto, el quinto intento en 300 segundos se
clasifica como advertencia. `access.cuenta.bloqueada` y `access.password.cambiada` con
`forzado=true` se registran como excepciones y se enrutan mediante R4. El contrato aún no define
eventos de login forzado ni de permisos indebidos.

Configuración: `ACCESS_EVENTS_STREAM`, `ACCESS_EVENTS_SUBJECT`, `ACCESS_EVENTS_DURABLE`,
`ACCESS_EVENTS_BATCH_SIZE`, `ACCESS_EVENTS_FETCH_TIMEOUT_SECONDS`, `LOGIN_FAILED_THRESHOLD` y
`LOGIN_FAILED_WINDOW_SECONDS`. El servicio no crea ni modifica el stream del broker.

### Regla 2: auto-respuesta con la Base de Conocimiento

Muchos eventos de usuario ya tienen una solución conocida. La regla 2 responde con el artículo
de la KB y envía una encuesta; si al usuario no le sirve, el evento sigue la clasificación normal.

**Cuándo aplica.** Al registrar un evento nuevo (no en duplicados) que cumple todo lo siguiente:

- `origin = USER` y llega con el JWT del propio usuario (sin `tickets:atender`). Un evento
  anónimo o registrado por un agente no consulta la KB, porque la KB filtra los artículos por la
  identidad de quien pregunta y no admite el token de servicio.
- **Dificultad fácil:** la prioridad calculada está en `KB_EASY_PRIORITIES` (por defecto `P3`
  y `P4`) o el evento no tiene prioridad. Los artículos de la KB no tienen campo de dificultad,
  por eso Eventos la deduce de la prioridad del evento.
- El motor de reglas confirma la regla 2. La regla 4 (seguridad) conserva su precedencia.
- `USE_REAL_KB=true` y la KB devuelve un artículo publicado con contenido para el título del
  evento (`GET /api/knowledge/v1/soluciones/?q=<título>&page_size=1`).

**Flujo.**

1. Eventos consulta la KB con un tiempo límite de `KB_TIMEOUT_SECONDS` (2 s).
2. Si la KB no responde a tiempo, falla o no tiene artículo, el evento continúa con la
   clasificación normal (reglas 4 a 9) y el historial anota el motivo.
3. Si hay artículo, la respuesta del `POST /events` incluye el bloque `kb_response` con la
   sección «Solución» del artículo (o todo el contenido si no tiene esa sección) y la encuesta.
   El evento queda en `NEW` y **no se enruta** mientras la encuesta espera respuesta, aunque
   lleguen duplicados.
4. El usuario responde la encuesta: «me sirvió» cierra el evento con `KB_RESOLVED`; «no me
   sirvió» lo devuelve a la clasificación normal.
5. Si nadie responde en `KB_SURVEY_TIMEOUT_HOURS` (48 h), el evento se cierra con `KB_RESOLVED`.
   Lo hace el worker `retry_routing`, que ya corre en el compose; no hace falta un proceso nuevo.

**Bloque `kb_response`** (también aparece en `GET /events/{id}`; se omite si no hubo
auto-respuesta):

```json
"kb_response": {
  "status": "AWAITING_FEEDBACK",
  "responded_at": "2026-11-29T18:00:00Z",
  "solution": {
    "article_ref": "10900000-0000-4000-8000-000000000002",
    "title": "No puedo conectarme a la VPN",
    "content": "1. Cierra el cliente de VPN.\n2. Vuelve a iniciar sesión.",
    "author_ref": "00000000-0000-4000-8000-000000000109"
  },
  "survey": {
    "question": "¿Te sirvió esta solución?",
    "expires_at": "2026-12-01T18:00:00Z",
    "answered_at": null,
    "resolved": null
  },
  "usage_registered": true
}
```

| `status` | Significado |
|---|---|
| `AWAITING_FEEDBACK` | Solución entregada; la encuesta espera respuesta |
| `RESOLVED` | El usuario respondió «me sirvió»; el evento se cerró con `KB_RESOLVED` |
| `NOT_RESOLVED` | El usuario respondió «no me sirvió»; el evento volvió a la clasificación |
| `EXPIRED` | La encuesta venció sin respuesta; el evento se cerró si seguía en `NEW` |

**Responder la encuesta:** `POST /api/v1/events/{id}/kb-survey` con `{"resolved": true}` o
`{"resolved": false}` y el JWT de quien reportó el evento. Devuelve el evento actualizado.

| Código | Cuándo |
|---|---|
| `200` | Respuesta registrada |
| `401` | Falta el JWT o no es válido |
| `403` | El JWT no es de quien reportó el evento (tampoco puede un agente) |
| `404` | El evento no existe |
| `409` (`kb_survey_not_pending`) | No hay encuesta pendiente: ya se respondió, venció, el evento no tuvo auto-respuesta o un agente ya lo tomó |
| `422` | Falta `resolved` o no es booleano |

**Uso del artículo.** Después del commit, Eventos registra el uso en la KB
(`POST /api/knowledge/v1/articulos/{id}/usos/`) con el JWT del usuario e
`interaccion_id` = id del evento, así que repetirlo no duplica el registro. Si falla, queda en
`usage_error` y se reintenta cuando el usuario responde la encuesta. Eventos nunca guarda el JWT.

**Historial.** Queda constancia con `rule_code = R2`: la auto-respuesta (`ROUTING`, con el
artículo y su autor), la falla de la KB (`SYSTEM`), «no me sirvió» (`NOTE`) y el cierre por
encuesta o vencimiento (`STATE_CHANGE`).

| Variable | Por defecto | Para qué |
|---|---|---|
| `USE_REAL_KB` | `false` | Interruptor de la regla 2. Con `false` no se consulta la KB y todo sigue la clasificación normal |
| `KNOWLEDGE_URL` | vacío | URL base de la KB, p. ej. `http://knowledge:8006` |
| `KB_TIMEOUT_SECONDS` | `2` | Tiempo límite de cada llamada a la KB |
| `KB_EASY_PRIORITIES` | `P3,P4` | Prioridades que cuentan como dificultad fácil (sin prioridad también cuenta) |
| `KB_SURVEY_TIMEOUT_HOURS` | `48` | Horas antes de cerrar una encuesta sin respuesta |

**Pruebas.**

- `tests/test_kb_auto_response.py` y `tests/test_kb_client.py`: flujo completo y cliente HTTP
  contra la KB simulada de `tests/fake_kb.py`, que sigue `contracts/knowledge/openapi.yaml`.
- `tests/test_kb_real.py`: con red real. Siempre corre la prueba del tiempo límite con un servidor
  TCP local que nunca responde. Las pruebas contra la KB real necesitan `INTEGRATION=1` y la KB
  levantada (`make up`); la del artículo publicado necesita además `KB_USER_JWT` (token de un
  usuario final emitido por Accesos) y `KB_QUERY` (texto que coincide con un artículo publicado):

```powershell
$env:INTEGRATION = "1"; $env:KB_USER_JWT = "<jwt>"; $env:KB_QUERY = "vpn"
uv run pytest -m integration tests/test_kb_real.py
```

**Dependencias y límites.**

- La KB debe habilitar para el usuario final las operaciones de consultar soluciones y registrar
  usos. Mientras responda `403` (u otro error), la regla 2 no se aplica y los eventos siguen la
  clasificación normal.
- El tiempo límite se aplica a cada fase de la llamada (conexión y lectura). La consulta ocurre
  dentro de la transacción del registro, así que el `POST /events` puede tardar hasta ese límite.

**Código:** `events/services/kb_response.py` (regla 2, encuesta y vencimiento),
`events/clients/knowledge.py` (cliente de la KB), `events/models/knowledge.py` (tabla
`event_kb_response`, migración `0009_kb_auto_response`), `events/views/knowledge.py` (encuesta) y
la condición de dificultad en `events/rules.py`.

### Ocurrencias en TimescaleDB y retención

Cada llegada de un evento escribe una fila en `event_occurrence`. Sin partición ni retención, la
tabla crece sin límite y el conteo por ventana de `similar_event_count` (regla 3) se vuelve lento.
La migración `0013_event_occurrence_hypertable` convierte la tabla en *hypertable* de TimescaleDB
y le aplica una política de retención.

**Qué cambia en la base.** La migración solo actúa en PostgreSQL; en SQLite (`make test`) no hace
nada.

| | Antes (`0012`) | Después (`0013`) |
|---|---|---|
| Tabla | Normal | Hypertable particionada por `occurred_at` en chunks de 7 días |
| Llave primaria | `id` | `(id, occurred_at)`: TimescaleDB exige que incluya la columna de partición |
| Llave foránea a `event` | Sí | No (ver abajo) |
| Índices | `ix_occ_fp_time`, `ix_occ_event_time` y el de `event_id` | Los mismos, con sus nombres |
| Compresión | No aplica | Apagada |
| Retención | Ninguna | `EVENT_OCCURRENCE_RETENTION_DAYS` (90 días por defecto) |

- La tabla se reconstruye: la original se renombra, la nueva se crea con
  `CREATE TABLE ... WITH (timescaledb.hypertable)`, se copian las filas y el contador del `id`, y
  se borra la original. No se pierden filas ni identificadores.
- El modelo de Django no cambia: sigue usando `id` como llave primaria y `makemigrations --check`
  no detecta cambios. En la base, `id` sigue siendo único porque lo genera su columna de
  identidad, aunque ya no lo garantiza una restricción por sí solo.
- **Sin llave foránea en PostgreSQL.** Al crear cada chunk, TimescaleDB le copia la llave foránea
  y para eso bloquea la tabla `event`; con registros simultáneos eso terminaba en *deadlock* (lo
  reproducía `tests/test_deduplication_concurrency.py`). Django sigue aplicando
  `on_delete=PROTECT`, así que borrar desde el ORM un evento con ocurrencias sigue fallando.

**Retención.**

| Variable | Por defecto | Para qué |
|---|---|---|
| `EVENT_OCCURRENCE_RETENTION_DAYS` | `90` | Días que se conservan las ocurrencias. `0` desactiva la retención; con un valor negativo el servicio no arranca |

- TimescaleDB ejecuta la política una vez al día y borra chunks completos: un chunk se borra
  cuando todas sus filas superan la retención, así que una ocurrencia puede durar hasta una
  semana más.
- Solo se borran ocurrencias. El evento conserva `occurrence_count`, `first_seen_at`,
  `last_seen_at` y su historial.
- La migración crea la política inicial con el valor de la variable. Para cambiarla después,
  cambia la variable, reinicia el servicio (para que la API valide con el valor nuevo) y ejecuta
  el comando. Mientras no lo ejecutes, la base conserva la política anterior.

```powershell
uv run python manage.py set_occurrence_retention
```

```text
Retención de event_occurrence: 90 días.
Retención de event_occurrence desactivada: las ocurrencias se guardan sin límite.
```

El comando termina con error, sin cambiar nada, cuando:

- alguna política de recurrencia activa tiene `window_days` mayor que la retención (las lista con
  su `#id`);
- la base no es PostgreSQL;
- `event_occurrence` todavía no es hypertable (falta aplicar `0013`).

**Ventana de recurrencia y retención.** Una política no puede contar ocurrencias que la retención
ya borró. Con retención `0` no hay límite.

- Si `EVENT_WINDOW_DAYS_DEFAULT` es mayor que la retención, el servicio no arranca
  (`ImproperlyConfigured`).
- `POST /api/v1/recurrence-policies` y `PATCH /api/v1/recurrence-policies/{id}` responden `422`
  (`validation_error`, con el mensaje en `fields.window_days`) si `window_days` supera la
  retención. El `PATCH` también lo revisa al reactivar una política (`is_active: true`) con la
  ventana que ya tenía.

**Efectos al desplegar.**

- La política corre en cuanto la migración la crea: al aplicar `0013` se borran de inmediato las
  ocurrencias que ya superan la retención.
- Mientras copia la tabla, la migración la bloquea y el registro de eventos espera. Con los
  volúmenes de prueba fue instantánea; no se ha medido con millones de filas.
- La idempotencia por `ingestion_key` solo alcanza a las ocurrencias que siguen guardadas y a la
  última clave recibida por cada evento, que también queda en su `payload` como `_ingestion_key`.
  Si una fuente reenvía una clave más antigua cuya ocurrencia ya se borró, el reenvío se registra
  como una llegada nueva.

**Rollback.** Desde `services/events`, con `DATABASE_URL` apuntando a la base:

```powershell
uv run python manage.py migrate events 0012   # vuelve a tabla normal
uv run python manage.py migrate events        # vuelve a aplicar la 0013
```

- El rollback reconstruye la tabla como tabla normal, con llave primaria `id` y la llave foránea
  `event_occurrence_event_id_fafa63f9_fk_event_id`. Conserva las filas, los `id`, el contador y
  los índices. La política de retención desaparece junto con la hypertable.
- Las ocurrencias que la retención ya borró no regresan.
- Al volver a aplicar `0013`, la política se crea otra vez con el valor de la variable y borra lo
  que ya la supere.
- Todo corre en una transacción: si algo falla, la tabla queda como estaba. Por ejemplo, si una
  ocurrencia apunta a un evento que ya no existe (solo pasa si se borraron eventos con SQL
  directo), la llave foránea no se puede crear y el rollback se revierte completo.
- Bloquea la tabla igual que la migración de ida.
- Se probó en la TimescaleDB del compose con dos ciclos `0012 → 0013 → 0012 → 0013`: filas,
  contenido, contador, índices y llave foránea quedaron idénticos en cada paso.

**Revisar en la base.** En la TimescaleDB del compose (el nombre del contenedor aparece en
`podman ps`):

```powershell
podman exec -it <contenedor-bd> psql -U events -d events -c "\d event_occurrence"
podman exec -it <contenedor-bd> psql -U events -d events -c "SELECT num_chunks, compression_enabled FROM timescaledb_information.hypertables WHERE hypertable_name = 'event_occurrence'"
podman exec -it <contenedor-bd> psql -U events -d events -c "SELECT proc_name, schedule_interval, config FROM timescaledb_information.jobs WHERE hypertable_name = 'event_occurrence'"
```

Con `0013` aplicada: llave primaria `(id, occurred_at)` sin llave foránea, la hypertable sin
compresión y un job `policy_retention` con `drop_after` igual a la retención. Después del
rollback, las dos consultas a `timescaledb_information` no devuelven filas y `\d` muestra la llave
primaria `id` y la llave foránea.

Para ver qué chunks recorre el conteo por ventana, usa una fecha fija; el plan solo debe listar
los chunks que cubren la ventana (aparecen como `_hyper_<n>_<m>_chunk`):

```sql
EXPLAIN SELECT count(*) FROM event_occurrence
WHERE fingerprint = '<huella>' AND occurred_at >= '<fecha de hace 7 días>';
```

**Pruebas.**

- `tests/test_occurrence_retention.py` (SQLite y PostgreSQL): validación de la variable al
  arrancar, el `422` de la API al crear, editar o reactivar una política, y la negativa del
  comando cuando una política activa tiene una ventana más larga. En SQLite comprueba además que
  el comando exige PostgreSQL.
- `tests/test_occurrence_hypertable.py` (solo PostgreSQL con TimescaleDB; en SQLite se omite):
  hypertable con chunks de 7 días y sin compresión, llave primaria `(id, occurred_at)` sin llave
  foránea y con sus índices, política inicial según la variable, el comando que reemplaza o quita
  la política, y que `similar_event_count` solo recorre el chunk de la ventana.
- Contra la TimescaleDB del compose (paso 4 de [`docs/README.md`](docs/README.md)). Las dos
  pruebas sueltas van con `--no-cov` porque la cobertura mínima se mide con toda la suite:

```powershell
$env:DATABASE_URL = "postgresql://events:events@127.0.0.1:5441/events"
uv run pytest --no-cov tests/test_occurrence_hypertable.py tests/test_occurrence_retention.py
uv run pytest                                   # toda la suite contra TimescaleDB
```

**Dependencias y límites.**

- Requiere una versión reciente de TimescaleDB que acepte
  `CREATE TABLE ... WITH (timescaledb.hypertable)`. Se probó con TimescaleDB 2.32.2 sobre
  PostgreSQL 16 (`timescale/timescaledb:latest-pg16`, la imagen del compose y de Helm).
- Ni el compose ni Helm definen `EVENT_OCCURRENCE_RETENTION_DAYS`, así que usan 90 días, y
  ninguno ejecuta `set_occurrence_retention`: después de cambiar la variable hay que correrlo a
  mano.
- El admin de Django (`/admin/`) no revisa la ventana contra la retención; solo la API.
- No hay prueba automática del rollback; se verificó a mano en la TimescaleDB del compose.

**Código:** `events/migrations/0013_event_occurrence_hypertable.py` (migración y rollback),
`events/management/commands/set_occurrence_retention.py` (comando), `config/settings.py`
(`EVENT_OCCURRENCE_RETENTION_DAYS` y `validate_occurrence_retention`),
`events/serializers/policies.py` (límite de `window_days`) y `.env.example`.

---

## English summary

Events service (Team 1, ITIL practice Monitoring and Event Management). It receives events from
systems and users, deduplicates them, classifies them with 9 rules and routes them: to Incidents
and Problems over HTTP, and to Access and Requests through the outbox and NATS JetStream. It also
computes priority and SLA, manages the event lifecycle and answers easy user events with a
Knowledge Base article (rule 2).

- **Run:** `make setup && make seed && make run` from `services/events` (http://localhost:8001),
  or `make up` from the repository root for the whole stack (then run `seed_defaults` once).
  Without `make`: `uv sync`, then `uv run python manage.py migrate`, `seed_defaults` and
  `runserver 0.0.0.0:8001`. Workers: `retry_routing --loop`, `publish_outbox --loop` and
  `consume_access_events`.
- **Configuration:** environment variables only (tables above and `.env.example`). `SECRET_KEY`
  is required unless `DEBUG=true`; with `DEBUG=false`, `ALLOWED_HOSTS` must list explicit hosts.
- **API:** `/api/events/v1` through the gateway (`/api/v1` directly). Event reads are anonymous,
  triage needs `tickets:atender`, configuration reads need any valid JWT and writes need
  `empresa:configurar`. Systems registered in `/sources` can send events with `X-API-Key`.
  Creating a resource returns `201` with `Location`. Contract v1.3.0 in
  `contracts/events/openapi.yaml`; Swagger UI at `/api/events/v1/docs/` and the schema at
  `/api/events/v1/schema/`.
- **Tests:** `make test` (unit, API and contract; at least 60 % coverage, 93.18 % at the final
  regression), `make test-e2e` and `make test-integration` against the compose,
  `scripts/ci-integration.sh` in CI, `make smoke` and the k6 load test.
- **Docs:** operations runbook (`docs/runbook-events.md`), rules and the Spanish ↔ code name
  equivalence (`docs/rules.md`), data model with the ER diagram (`docs/README.md`),
  deduplication, outbox and deployment.
