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
uv run python manage.py migrate
uv run python manage.py runserver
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
uv run python manage.py migrate
uv run python manage.py runserver
```

### Monorepo rules
Work **only inside this folder**. If you must change another one, open a separate PR or coordinate with its owners. Guide: [`CONTRIBUTING.en.md`](../../CONTRIBUTING.en.md).

### Rutas y apps del servicio

| Ruta | App | Descripción |
|---|---|---|
| `GET /health/live` | `core` | Liveness: el proceso responde (`{"status": "ok"}`). |
| `GET /health/ready` | `core` | Readiness: ejecuta `SELECT 1` en la BD y muestra `outbox_pending` (mensajes pendientes); el contador no afecta el estado saludable. Devuelve `503` si la BD no responde. |
| `GET /api/v1/events` | `events` | Lista eventos. |
| `POST /api/v1/events` | `events` | Registra y deduplica eventos; el JWT es opcional. |
| `GET /api/v1/events/{id}` | `events` | Devuelve el detalle de un evento. |
| `PATCH /api/v1/events/{id}` | `events` | Reclasifica y asigna; requiere JWT con `tickets:atender`. |
| `POST /api/v1/events/{id}/transitions` | `events` | Cambia el estado; requiere JWT con `tickets:atender`. |
| `GET /api/v1/events/{id}/transitions` | `events` | Lista las transiciones permitidas. |
| `POST /api/v1/events/{id}/kb-survey` | `events` | Responde la encuesta de la regla 2; requiere el JWT de quien reportó el evento. |
| `GET /api/v1/events/notifications` | `events` | Lista las notificaciones del usuario autenticado. |
| `PATCH /api/v1/events/notifications/{id}` | `events` | Marca como leída una notificación propia. |
| `GET /api/v1/services` | `events` | Lista el catálogo de servicios; requiere JWT de cualquier rol. |
| `POST /api/v1/services` | `events` | Crea un servicio; requiere JWT con `empresa:configurar`. |
| `GET /api/v1/services/{id}` | `events` | Devuelve un servicio; requiere JWT de cualquier rol. |
| `PUT`, `PATCH`, `DELETE /api/v1/services/{id}` | `events` | Reemplaza, modifica o elimina un servicio; requiere JWT con `empresa:configurar`. |
| `GET /api/v1/priority-matrix` | `events` | Devuelve las nueve celdas de la matriz de prioridad; requiere JWT de cualquier rol. |
| `PUT /api/v1/priority-matrix/{impact}/{urgency}` | `events` | Cambia la prioridad base de una celda; requiere JWT con `empresa:configurar`. |
| `/api/schema/`, `/api/docs/` | `config` | Esquema OpenAPI y Swagger UI (drf-spectacular). |
| `/admin/` | `config` | Admin de Django. |

- `core`: salud del servicio (`core/urls.py`, `core/views.py`).
- `events`: lógica de eventos, registrada en `INSTALLED_APPS` (`config/settings.py`) y enrutada en `config/urls.py` con `include("events.urls")`.
- `events/outbox/`: publicación de mensajes al broker con el patrón *outbox* (ver [Publicación al broker](#publicación-al-broker-outbox)).

### Correlación y monitoreo

El servicio acepta un `X-Correlation-ID` con formato UUID; si falta o no es válido, genera un UUID4.
El identificador se devuelve en la respuesta, se incluye en los logs JSON y se propaga al sobre
de los mensajes del outbox. `/health/ready` expone `outbox_pending`; si no se puede consultar el
contador, devuelve `null` sin degradar la salud mientras la base de datos esté disponible.
Si un navegador debe leer la cabecera entre orígenes, Plataforma debe exponerla mediante CORS.

### Configuración (`SECRET_KEY`)

1. Copia `.env.example` a `.env`.
2. Define `SECRET_KEY` en tu `.env` (genera una con `python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"`).
3. Sin `SECRET_KEY` el servicio no arranca (`ImproperlyConfigured`), salvo con `DEBUG=true` o bajo pytest, donde se usa una clave insegura de desarrollo.

No subas tu clave real al repositorio: el `.env` está ignorado por git.

En producción, `DEBUG` debe ser `false` y `ALLOWED_HOSTS` debe contener una lista explícita de
hosts permitidos; el servicio no arranca si la lista está vacía o contiene `*`. Para limitar las
solicitudes se usan `DATA_UPLOAD_MAX_MEMORY_SIZE` (256 KiB por defecto), `EVENT_PAYLOAD_MAX_BYTES`
(64 KiB) y `EVENT_MESSAGE_MAX_LENGTH` (10 000 caracteres). El gateway/despliegue debe aplicar el
mismo límite de cuerpo HTTP o uno superior al del servicio.

Para validar JWT de Accesos, configura `JWT_PUBLIC_KEY` (PEM con saltos de línea escapados
como `\n`) o `JWT_JWKS_URL`, pero no ambos. `JWT_ISSUER` debe coincidir con el emisor de
Accesos, `JWT_ALGORITHM` con su algoritmo (por defecto `RS256`) y `EMPRESA_ID` con la empresa
del stack (vacío = no se compara). Qué operaciones piden JWT y con qué permiso está en
[Autenticación y permisos](#autenticación-y-permisos-jwt-de-accesos).
`EVENTS_DEFAULT_ASSIGNMENT_SLA_PRIORITY` elige la prioridad global de respaldo (por defecto
`P3`); debe existir una `SlaPolicy` global para esa prioridad o la asignación falla con `422`.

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
| `POST /events` | Anónimo o JWT válido; un Bearer inválido responde `401` |
| `PATCH /events/{id}`, `POST /events/{id}/transitions` | JWT con `tickets:atender` |
| `GET /events/notifications`, `PATCH /events/notifications/{id}` | JWT de cualquier rol (solo las notificaciones propias) |
| `POST /events/{id}/kb-survey` | JWT de quien reportó el evento |
| `GET /services`, `GET /services/{id}`, `GET /priority-matrix` | JWT de cualquier rol |
| `POST /services`, `PUT`/`PATCH`/`DELETE /services/{id}`, `PUT /priority-matrix/{impact}/{urgency}` | JWT con `empresa:configurar` |

**Respuestas de error.** Siguen el esquema `Error` del contrato (`{code, detail}`):

| Código | `code` | Cuándo |
|---|---|---|
| `401` | `not_authenticated` | Falta el JWT en una operación que lo exige |
| `401` | `token_not_valid` | El JWT no pasa la validación: firma, algoritmo, vencimiento, emisor, claims o empresa |
| `401` | `authentication_failed` | En `POST /events`, `Authorization` no usa el esquema Bearer |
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

### Ejecución local sin `make` (Windows / PowerShell)

Desde `services/events`:

```powershell
cp .env.example .env
uv sync
uv run python manage.py migrate --noinput
uv run python manage.py seed_defaults            # valores por defecto de la empresa (`make seed`)
uv run python manage.py runserver 0.0.0.0:8001   # equivalente a `make run`
uv run python manage.py publish_outbox           # publica los mensajes pendientes al broker
uv run pytest                                    # equivalente a `make test`
```

- Sin `DATABASE_URL` se usa SQLite (`db.sqlite3`), no hace falta PostgreSQL en desarrollo.
- El puerto por defecto es `8001` (en el Makefile: `make run PORT=8080`).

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
empresa puede editar desde `/admin/`.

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
  `--reset` o edítala en `/admin/`. Para los demás tipos sigue aplicando el valor de las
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
| `event.routed` | `events.routed.<destino>` | Listo en `enqueue_routed`; lo usará el enrutamiento de las reglas hacia otros servicios |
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
