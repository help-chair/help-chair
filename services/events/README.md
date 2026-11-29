# services/events

[English below ↓](#english)

> Gestión de Eventos: recibe, filtra, clasifica, prioriza y enruta eventos (punto de entrada del stack). / Event Management: receives, filters, classifies, prioritises and routes events (stack entry point).

| | |
|---|---|
| **Equipo / Team** | Gestión de Eventos / Event Management |
| **Práctica ITIL v4 / ITIL v4 practice** | Monitoring and Event Management |
| **Imagen / Image** | `ghcr.io/help-chair/hc-events` |
| **Contratos / Contracts** | `contracts/` |

## Español

### Responsabilidad
<!-- Qué hace esta carpeta y qué NO hace -->

### Stack tecnológico
- Lenguaje / framework: Python / Django
- Base de datos: TimescaleDB

### Contrato mínimo de servicio
- [ ] `Dockerfile` y usuario no root
- [ ] `GET /health/live` y `GET /health/ready`
- [ ] Configuración solo por variables de entorno (`.env.example`)
- [ ] Logs en JSON
- [ ] API documentada con OpenAPI en `contracts/`; eventos según `contracts/messages/`
- [ ] Imagen publicada en `ghcr.io/help-chair/hc-events`
- [ ] `requests`/`limits` de recursos declarados
- [ ] Cierre ordenado con `SIGTERM`
- [ ] Workflow de CI propio, filtrado por esta ruta (ver `../../CONTRIBUTING.md`)

### Ejecución local
```bash
cp .env.example .env
# TODO: comandos para levantar el servicio
```

### Reglas del monorepo
Trabaja **solo dentro de esta carpeta**. Si necesitas tocar otra, abre un PR separado o coordínate con sus dueños. Guía: [`CONTRIBUTING.md`](../../CONTRIBUTING.md).

---

## English

### Responsibility
<!-- What this folder does and does NOT do -->

### Tech stack
- Language / framework: _to be defined by the team_
- Database: _to be defined by the team_ (owned by this service)

### Minimum service contract
See the checklist above.

### Running locally
```bash
cp .env.example .env
# TODO: commands to start the service
```

### Monorepo rules
Work **only inside this folder**. If you must change another one, open a separate PR or coordinate with its owners. Guide: [`CONTRIBUTING.en.md`](../../CONTRIBUTING.en.md).

### Rutas y apps del servicio

| Ruta | App | Descripción |
|---|---|---|
| `GET /health/live` | `core` | Liveness: el proceso responde (`{"status": "ok"}`). |
| `GET /health/ready` | `core` | Readiness: ejecuta `SELECT 1` en la BD. Devuelve `{"status": "ok", "database": "up"}` o `503` con `"database": "down"`. |
| `GET /api/v1/events` | `events` | Lista eventos. |
| `POST /api/v1/events` | `events` | Registra y deduplica eventos. |
| `GET /api/v1/events/{id}` | `events` | Devuelve el detalle de un evento. |
| `PATCH /api/v1/events/{id}` | `events` | Reclasifica y asigna; requiere JWT con `tickets:atender`. |
| `POST /api/v1/events/{id}/transitions` | `events` | Cambia el estado; requiere JWT con `tickets:atender`. |
| `GET /api/v1/events/{id}/transitions` | `events` | Lista las transiciones permitidas. |
| `GET /api/v1/events/notifications` | `events` | Lista las notificaciones del usuario autenticado. |
| `PATCH /api/v1/events/notifications/{id}` | `events` | Marca como leída una notificación propia. |
| `/api/schema/`, `/api/docs/` | `config` | Esquema OpenAPI y Swagger UI (drf-spectacular). |
| `/admin/` | `config` | Admin de Django. |

- `core`: salud del servicio (`core/urls.py`, `core/views.py`).
- `events`: lógica de eventos, registrada en `INSTALLED_APPS` (`config/settings.py`) y enrutada en `config/urls.py` con `include("events.urls")`.
- `events/outbox/`: publicación de mensajes al broker con el patrón *outbox* (ver [Publicación al broker](#publicación-al-broker-outbox)).

### Configuración (`SECRET_KEY`)

1. Copia `.env.example` a `.env`.
2. Define `SECRET_KEY` en tu `.env` (genera una con `tests/secretkey_gen.py` o con `python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"`).
3. Sin `SECRET_KEY` el servicio no arranca (`ImproperlyConfigured`), salvo con `DEBUG=true` o bajo pytest, donde se usa una clave insegura de desarrollo.

No subas tu clave real al repositorio: el `.env` está ignorado por git.

Para validar JWT de Accesos, configura `JWT_PUBLIC_KEY` (PEM con saltos de línea escapados
como `\n`) o `JWT_JWKS_URL`, pero no ambos. `JWT_ISSUER` debe coincidir con el emisor de
Accesos. El JWT de creación es opcional; las operaciones de gestión y las notificaciones
requieren Bearer. `EVENTS_DEFAULT_ASSIGNMENT_SLA_PRIORITY` elige la prioridad global de
respaldo (por defecto `P3`); debe existir una `SlaPolicy` global para esa prioridad o la
asignación falla con `422`.

### Triage manual, SLA y notificaciones

El triage manual se hace sobre el evento original: `PATCH /events/{id}` requiere
`tickets:atender`, y al pasar a `ASSIGNED` debe existir responsable o grupo. La transición
alternativa `POST /events/{id}/transitions` aplica la misma validación. Ambos flujos calculan
el SLA desde `first_seen_at` en minutos corridos; por eso una fecha objetivo puede estar
vencida si el evento permaneció mucho tiempo en triage. Si no hay una política aplicable ni
la política global de respaldo, toda la operación se revierte.

Al asignar o cambiar responsable estando `ASSIGNED`, se guarda una notificación in-app con
el estado y las fechas SLA. Solo el `sub` destinatario puede consultarla o marcarla como
leída. Si el evento no tiene `reporter_ref`, se conserva una notificación de auditoría sin
destinatario visible.

Para R9, Eventos conserva el mensaje contractual `event.state_changed`. La sincronización
de clasificación y responsable con el incidente remoto requiere una futura extensión de
`contracts/messages/` y un consumidor de Incidencias; esta feature no modifica ese contrato.

### Ejecución local sin `make` (Windows / PowerShell)

Desde `services/events`:

```powershell
cp .env.example .env
uv sync
uv run python manage.py migrate --noinput
uv run python manage.py runserver 0.0.0.0:8001   # equivalente a `make run`
uv run python manage.py publish_outbox           # publica los mensajes pendientes al broker
uv run pytest                                    # equivalente a `make test`
```

- Sin `DATABASE_URL` se usa SQLite (`db.sqlite3`), no hace falta PostgreSQL en desarrollo.
- El puerto por defecto es `8001` (en el Makefile: `make run PORT=8080`).

### Publicación al broker (outbox)

Los demás servicios se enteran de los cambios de Eventos **sin acoplarse ni perder mensajes** gracias al patrón *outbox*, en dos pasos:

1. **Escritura:** al registrar un evento o cambiar su estado, `events/outbox/messages.py` guarda el mensaje en la tabla `outbox_message` dentro de la **misma transacción**. Si el cambio se revierte, el mensaje también.
2. **Publicación:** `manage.py publish_outbox` lee los mensajes pendientes, los envuelve en el sobre común (`contracts/messages/event-envelope.json`) y los publica en NATS JetStream (`events/outbox/jetstream.py`), con reintentos.

| Mensaje | Subject | Cuándo se escribe |
|---|---|---|
| `event.state_changed` | `events.state_changed` | Alta del evento (`from_state` nulo → `NEW`) y cada transición, incluidas la asignación y el cierre automático de la regla 1 |
| `event.routed` | `events.routed.<destino>` | Listo en `enqueue_routed`; lo usará el enrutamiento de las reglas hacia otros servicios |

- **Stream:** `EVENTS` con los subjects `events.>`; el publicador lo crea si no existe.
- **Idempotencia:** el `id` del sobre es el de `outbox_message` y viaja en la cabecera `Nats-Msg-Id`; JetStream y los consumidores descartan los duplicados.
- **Broker caído:** los mensajes quedan `PENDING` y salen en el siguiente pase, en el mismo orden. Una caída nunca los marca como `FAILED`.
- **Mensaje inválido:** se reintenta con espera exponencial (5 s, 10 s, 20 s… hasta 15 min) y, al llegar a `OUTBOX_MAX_ATTEMPTS`, pasa a `FAILED`. Se revisa y se reintenta desde `/admin/` (*Mensajes de salida*).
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
- El worker (`publish_outbox --loop`) en el compose y en Helm lo agrega Plataforma (`platform/deploy`).
- Detalle completo (garantías, plan B y qué debe ofrecer cada receptor REST): [`docs/outbox.md`](docs/outbox.md).

### Consumo de eventos de Accesos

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

