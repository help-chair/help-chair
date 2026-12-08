# Modelo de datos — Servicio de Eventos

## 1. Convenciones

| Tema | Decisión |
|---|---|
| Identificadores | `Event.id` es **UUID** (se comparte con otros servicios y viaja en los mensajes); el resto usa `bigint` autoincremental |
| Referencias a otros servicios | Campos `*_ref` (texto o UUID), **sin llave foránea**: cada servicio tiene su BD. Ejemplos: usuario (Accesos), artículo (KB), destino (Peticiones, Incidencias, Problemas) |
| Base de Conocimiento | Es de otro servicio (equipo de Problemas). Eventos la consulta **solo por API**; guarda `article_ref` y una instantánea (título, autor y solución mostrada) |
| Enumeraciones | `TextChoices` de Django guardados como texto (legibles en SQL); no se usan tipos `ENUM` de PostgreSQL |
| Fechas | `timestamptz` en UTC (`USE_TZ = True`) |
| Huella de auditoría | Todas las tablas de configuración y estado heredan `AuditModel`: `created_at`, `updated_at`, `created_by_ref`, `updated_by_ref`. En las acciones por API, `*_by_ref` es el `sub` del JWT de Accesos (nunca una cabecera); `system` en los datos que siembra el servicio |
| Huella de deduplicación | `fingerprint` (SHA-256 en hexadecimal, 64 caracteres) en `event` y `event_occurrence` |
| Series de tiempo | Solo `event_occurrence` es *hypertable* de TimescaleDB (migración `0013`, solo en PostgreSQL), con retención configurable |

## 2. Ciclo de vida de un evento

![Ciclo de vida de un evento](diagrams/life_cycle_event.png)


## 3. Diagrama entidad-relación

Generado a partir de los modelos de `events/models/` (migraciones hasta `0015`). GitHub lo dibuja
a partir del texto: si cambias un modelo, actualiza aquí la tabla correspondiente en el mismo PR.
Las tablas con `AuditModel` (`business_service`, `sla_policy`, `priority_matrix`,
`priority_modifier`, `event_source`, `recurrence_policy` y `event`) tienen además `created_at`,
`updated_at`, `created_by_ref` y `updated_by_ref`, que no se repiten en el diagrama.

```mermaid
erDiagram
    business_service {
        bigint id PK
        varchar code UK
        varchar name
        text description
        varchar importance "CRITICAL, HIGH, MEDIUM, LOW"
        varchar owner_department_ref
        boolean is_active
    }
    sla_policy {
        bigint id PK
        bigint service_id FK "nulo = política global"
        varchar priority "P1 a P4"
        integer response_minutes
        integer resolution_minutes
        boolean uses_business_hours
    }
    priority_matrix {
        bigint id PK
        varchar impact "HIGH, MEDIUM, LOW"
        varchar urgency "HIGH, MEDIUM, LOW"
        varchar priority "P1 a P4"
    }
    priority_modifier {
        bigint id PK
        varchar code UK
        varchar condition_field
        varchar condition_value
        smallint levels_delta
        boolean is_active
    }
    recurrence_policy {
        bigint id PK
        varchar event_type
        varchar category "vacío = cualquiera"
        bigint service_id FK "nulo = cualquiera"
        integer threshold_count "N"
        integer window_days "T"
        varchar action "WATCH_ALERT, CREATE_PROBLEM"
        boolean is_active
    }
    event_source {
        bigint id PK
        varchar name UK
        varchar kind "SERVICE, WEBHOOK, USER_FORM, INTERNAL"
        varchar api_key_hash UK "solo el hash"
        boolean is_active
    }
    event {
        uuid id PK
        varchar origin
        varchar event_type
        varchar category
        varchar title
        text message
        jsonb payload
        bigint service_id FK
        bigint source_id FK
        varchar impact
        varchar urgency
        varchar priority
        varchar base_priority
        varchar state
        boolean action_required
        varchar fingerprint "único entre los abiertos"
        integer occurrence_count
        timestamptz first_seen_at
        timestamptz last_seen_at
        varchar reporter_ref
        varchar assigned_to_ref
        varchar assigned_group_ref
        bigint sla_policy_id FK
        timestamptz response_due_at
        timestamptz resolution_due_at
        timestamptz resolved_at
        timestamptz closed_at
        varchar closure_code
        text state_reason
        integer recurrence_threshold
        integer recurrence_window_days
        varchar recurrence_action
    }
    event_occurrence {
        bigint id PK "PK (id, occurred_at)"
        timestamptz occurred_at PK "partición de la hypertable"
        uuid event_id FK "sin FK en PostgreSQL"
        varchar fingerprint
        varchar source
        jsonb payload
        varchar ingestion_key
        timestamptz received_at
        varchar match_kind "NEW, EXACT, FUZZY"
        float8 similarity
    }
    event_history {
        bigint id PK
        uuid event_id FK
        timestamptz changed_at
        varchar change_type
        varchar actor_type
        varchar actor_ref
        varchar from_state
        varchar to_state
        varchar field_name
        jsonb old_value
        jsonb new_value
        text description
        varchar rule_code
        jsonb metadata
    }
    event_routing {
        bigint id PK
        uuid event_id FK
        varchar destination
        varchar rule_code
        varchar status "SENT, PENDING, TRIAGE"
        varchar remote_id
        integer attempts
        text last_error
        timestamptz last_attempt_at
        timestamptz sent_at
        timestamptz created_at
        timestamptz updated_at
    }
    event_kb_response {
        bigint id PK
        uuid event_id FK, UK
        varchar article_ref
        varchar article_title
        varchar author_ref
        text solution
        varchar status
        timestamptz responded_at
        timestamptz survey_expires_at
        timestamptz answered_at
        timestamptz usage_registered_at
        varchar usage_error
    }
    event_notification {
        uuid id PK
        uuid event_id FK
        varchar recipient_ref
        varchar state
        timestamptz response_due_at
        timestamptz resolution_due_at
        timestamptz created_at
        timestamptz read_at
    }
    outbox_message {
        uuid id PK "id del sobre"
        uuid aggregate_id "event.id, sin FK"
        varchar message_type
        smallint version
        varchar subject
        jsonb payload
        timestamptz occurred_at
        uuid correlation_id
        varchar status "PENDING, PUBLISHED, FAILED"
        integer attempts
        timestamptz next_attempt_at
        text last_error
        timestamptz created_at
        timestamptz published_at
    }
    processed_access_message {
        uuid id PK "id del sobre de Accesos"
        varchar message_type
        varchar login_group_key
        timestamptz occurred_at
        timestamptz processed_at
        uuid event_id FK
    }
    events_accessloginfailuregroup {
        varchar key PK
        timestamptz created_at
    }

    business_service ||--o{ sla_policy : "SLA por servicio"
    business_service |o--o{ recurrence_policy : "umbral por servicio"
    business_service |o--o{ event : "servicio afectado"
    event_source |o--o{ event : "fuente que lo envía"
    sla_policy |o--o{ event : "SLA aplicado"
    event ||--o{ event_occurrence : "cada llegada"
    event ||--o{ event_history : "auditoría"
    event ||--o{ event_routing : "envíos a destinos"
    event ||--o| event_kb_response : "regla 2"
    event ||--o{ event_notification : "avisos de asignación"
    event |o--o{ processed_access_message : "mensaje de Accesos"
    event ||..o{ outbox_message : "mensajes publicados"
```

`priority_matrix`, `priority_modifier` y `events_accessloginfailuregroup` no se relacionan con
otras tablas: el cálculo de prioridad las lee por valor y la última solo sirve de bloqueo al contar
fallos de login concurrentes. Las líneas punteadas son referencias sin llave foránea.

## 4. Relaciones y borrado

| Desde | Hacia | Al borrar el destino | Notas |
|---|---|---|---|
| `sla_policy.service_id` | `business_service` | `CASCADE` | Las políticas de un servicio se borran con él |
| `recurrence_policy.service_id` | `business_service` | `PROTECT` | La API responde `409` si el servicio está en uso |
| `event.service_id` | `business_service` | `PROTECT` | |
| `event.source_id` | `event_source` | `PROTECT` | Una fuente con eventos se desactiva, no se borra (`409 source_in_use`) |
| `event.sla_policy_id` | `sla_policy` | `PROTECT` | |
| `event_occurrence.event_id` | `event` | `PROTECT` (en Django) | En PostgreSQL no hay FK: ver la tabla en la sección 6 |
| `event_history`, `event_routing`, `event_kb_response`, `event_notification` → `event_id` | `event` | `PROTECT` | Un evento con historia nunca se borra |
| `processed_access_message.event_id` | `event` | `SET_NULL` | |
| `outbox_message.aggregate_id` | `event.id` | sin FK | El mensaje sobrevive aunque cambie el evento |

Las transiciones permitidas se definen **en código** (`ALLOWED_TRANSITIONS`), no en una tabla.

## 5. Enumeraciones

Se guardan como texto (`TextChoices` de Django). Fuente: `events/models/choices.py`.

| Enum | Valores |
|---|---|
| `EventOrigin` | `USER`, `SYSTEM` |
| `EventType` (ITIL) | `INFORMATION`, `WARNING`, `EXCEPTION` |
| `EventCategory` | `SECURITY`, `REQUEST`, `FAILURE`, `CHANGE`, `GENERAL` |
| `EventState` | `NEW`, `ASSIGNED`, `IN_PROGRESS`, `ON_HOLD`, `RESOLVED`, `CLOSED`, `REJECTED`, `CANCELLED`, `REOPENED` |
| `Impact` / `Urgency` | `HIGH`, `MEDIUM`, `LOW` |
| `Priority` | `P1` (crítica), `P2` (alta), `P3` (media), `P4` (baja) |
| `ServiceImportance` | `CRITICAL`, `HIGH`, `MEDIUM`, `LOW` |
| `Destination` ([`rules.md`](rules.md)) | `LOG_ONLY`, `SOLUTION_AUTHOR`, `EVENTS`, `ACCESS`, `REQUESTS`, `INCIDENTS`, `PROBLEMS` |
| `RoutingStatus` | `PENDING`, `SENT`, `TRIAGE` |
| `ClosureCode` | `AUTO_LOGGED`, `KB_RESOLVED`, `SOLVED`, `NOT_APPLICABLE` |
| `ChangeType` | `STATE_CHANGE`, `ASSIGNMENT`, `PRIORITY_CHANGE`, `CLASSIFICATION`, `ROUTING`, `NOTE`, `SYSTEM` |
| `ActorType` | `USER`, `SYSTEM`, `RULE` |
| `KbResponseStatus` | `AWAITING_FEEDBACK`, `RESOLVED`, `NOT_RESOLVED`, `EXPIRED` |
| `MatchKind` | `NEW`, `EXACT`, `FUZZY` |
| `ModifierField` | `SERVICE_IMPORTANCE`, `EVENT_CATEGORY`, `EVENT_TYPE`, `OCCURRENCE_COUNT` |
| `OutboxStatus` | `PENDING`, `PUBLISHED`, `FAILED` |
| `RecurrenceAction` | `WATCH_ALERT`, `CREATE_PROBLEM` |
| `SourceKind` | `SERVICE`, `WEBHOOK`, `USER_FORM`, `INTERNAL` |

## 6. Diccionario de datos

«Nulo = no» con valor por defecto vacío (`''`) significa que el campo es opcional pero se guarda
como texto vacío, no como `NULL`. «Auditoría» son las cuatro columnas de `AuditModel`.

### `business_service`
Servicio de TI del catálogo de la empresa, con su importancia. API: `/services`.

| Campo | Tipo | Nulo | Notas |
|---|---|---|---|
| id | bigint PK | no | |
| code | varchar(50) | no | único; no se puede cambiar por la API |
| name | varchar(120) | no | |
| description | text | no | vacío por defecto |
| importance | varchar(10) | no | `ServiceImportance`; la usa un modificador de prioridad |
| owner_department_ref | varchar(64) | no | departamento dueño (vive en Accesos); vacío por defecto |
| is_active | boolean | no | `true` por defecto |
| auditoría | | | |

### `sla_policy`
Tiempos objetivo por prioridad. `service_id` nulo = política global de la empresa. API: `/sla-policies`.

| Campo | Tipo | Nulo | Notas |
|---|---|---|---|
| id | bigint PK | no | |
| service_id | bigint FK `business_service` | sí | `CASCADE` |
| priority | varchar(10) | no | `P1` a `P4` |
| response_minutes | integer | no | ≥ 1 |
| resolution_minutes | integer | no | ≥ `response_minutes` |
| uses_business_hours | boolean | no | `false` = 24×7; el horario laboral no está implementado |
| auditoría | | | |

Restricciones: únicos (`service_id`, `priority`) y (`priority`) cuando `service_id` es nulo.
`seed_defaults` siembra las 4 políticas globales.

### `priority_matrix`
Prioridad base a partir de impacto × urgencia. API: `/priority-matrix`.

| Campo | Tipo | Nulo | Notas |
|---|---|---|---|
| id | bigint PK | no | |
| impact | varchar(10) | no | `HIGH`, `MEDIUM`, `LOW` |
| urgency | varchar(10) | no | `HIGH`, `MEDIUM`, `LOW` |
| priority | varchar(10) | no | `P1` a `P4` |
| auditoría | | | |

Restricción: único (`impact`, `urgency`). `seed_defaults` siembra las 9 celdas.

### `priority_modifier`
Ajustes al cálculo de prioridad (ver [Prioridad de eventos](#prioridad-de-eventos)). Se editan en `/admin/`.

| Campo | Tipo | Nulo | Notas |
|---|---|---|---|
| id | bigint PK | no | |
| code | varchar(50) | no | único |
| condition_field | varchar(20) | no | `ModifierField` |
| condition_value | varchar(50) | no | por ejemplo `CRITICAL` o `10` |
| levels_delta | smallint | no | `+1` sube un nivel, `-1` baja uno |
| is_active | boolean | no | `true` por defecto |
| auditoría | | | |

`seed_defaults` siembra 3 modificadores.

### `recurrence_policy`
Umbral N y ventana T de las reglas 3 y 7. API: `/recurrence-policies`.

| Campo | Tipo | Nulo | Notas |
|---|---|---|---|
| id | bigint PK | no | |
| event_type | varchar(12) | no | `EventType`; vacío (`null` en la API) = cualquier tipo |
| category | varchar(15) | no | `EventCategory`; vacío = cualquier categoría |
| service_id | bigint FK `business_service` | sí | nulo = cualquier servicio; `PROTECT` |
| threshold_count | integer | no | N, ≥ 1 |
| window_days | integer | no | T en días, ≥ 1 y no mayor que la retención de `event_occurrence`; lo usa la alerta de la regla 3 |
| action | varchar(20) | no | `CREATE_PROBLEM` (por defecto: la regla 7 envía a Problemas) o `WATCH_ALERT` (solo vigila y alerta) |
| is_active | boolean | no | `true` por defecto |
| auditoría | | | |

Restricciones: únicos (`event_type`, `category`, `service_id`) y (`event_type`, `category`)
cuando `service_id` es nulo. Gana la política activa más específica. `seed_defaults` siembra la
de `WARNING` sin categoría ni servicio (3 en 7, `CREATE_PROBLEM`).

### `event_source`
Fuentes que envían eventos; las de tipo `WEBHOOK` y `SERVICE` pueden tener clave de API. API: `/sources`.

| Campo | Tipo | Nulo | Notas |
|---|---|---|---|
| id | bigint PK | no | |
| name | varchar(100) | no | único; es el `source_name` del registro |
| kind | varchar(12) | no | `SourceKind`; no se puede cambiar por la API |
| api_key_hash | varchar(128) | no | hash de la clave; vacío si la fuente no usa clave. La clave en claro solo se muestra al crear o rotar |
| is_active | boolean | no | una fuente inactiva no puede registrar eventos con su clave |
| auditoría | | | |

Restricción: único (`api_key_hash`) cuando no está vacío (migración `0014`).

### `event`
Estado actual de cada evento deduplicado: un registro por evento, aunque llegue muchas veces.

| Campo | Tipo | Nulo | Notas |
|---|---|---|---|
| id | uuid PK | no | se comparte con otros servicios y viaja en los mensajes |
| origin | varchar(10) | no | `USER` o `SYSTEM` |
| event_type | varchar(12) | no | `INFORMATION`, `WARNING`, `EXCEPTION` (lo asigna la regla aplicada) |
| category | varchar(15) | no | `EventCategory`; `GENERAL` por defecto |
| title | varchar(200) | no | |
| message | text | no | hasta `EVENT_MESSAGE_MAX_LENGTH` caracteres |
| payload | jsonb | no | datos crudos, hasta `EVENT_PAYLOAD_MAX_BYTES`; `_ingestion_key` guarda la última clave de idempotencia |
| service_id | bigint FK `business_service` | sí | |
| source_id | bigint FK `event_source` | sí | |
| impact / urgency | varchar(10) | no | entradas de la matriz; vacío si no se informaron |
| priority | varchar(10) | no | prioridad final (`P1` a `P4`); vacío si no se pudo calcular |
| base_priority | varchar(10) | sí | prioridad de la matriz antes de los modificadores |
| state | varchar(12) | no | `EventState`; `NEW` por defecto |
| action_required | boolean | no | `false` = informativo sin acción (regla 1) |
| fingerprint | varchar(64) | no | SHA-256 del texto normalizado ([`deduplication.md`](deduplication.md)) |
| occurrence_count | integer | no | total de llegadas; empieza en 1 |
| first_seen_at / last_seen_at | timestamptz | no | primera y última llegada |
| reporter_ref | varchar(64) | no | `sub` de quien reportó; vacío si fue anónimo |
| assigned_to_ref / assigned_group_ref | varchar(64) | no | responsable y grupo; vacíos hasta el triage |
| sla_policy_id | bigint FK `sla_policy` | sí | política aplicada al asignar |
| response_due_at / resolution_due_at | timestamptz | sí | vencimientos SLA, desde `first_seen_at` en minutos corridos |
| resolved_at / closed_at | timestamptz | sí | nulos al registrar |
| closure_code | varchar(20) | no | `ClosureCode`; vacío hasta cerrar |
| state_reason | text | no | motivo indicado en la última transición (por ejemplo, rechazo o cancelación) |
| recurrence_threshold / recurrence_window_days / recurrence_action | integer / integer / varchar(20) | sí / sí / no | copia de la política de recurrencia aplicada al registrar |
| auditoría | | | |

Restricciones e índices:
- **Único parcial** sobre `fingerprint` mientras `state` no sea `CLOSED`, `REJECTED` ni
  `CANCELLED`: un solo evento abierto por huella.
- Índices (`state`), (`state`, `priority`), (`service_id`, `state`), (`assigned_to_ref`, `state`)
  y (`created_at` descendente).

### `event_occurrence` (hypertable de TimescaleDB)
Cada llegada cruda de un evento. Sirve para contar las repeticiones dentro de la ventana T,
analizar tendencias y aplicar retención. En PostgreSQL la migración `0013` la convierte en
hypertable con chunks de 7 días por `occurred_at`; en SQLite es una tabla normal.

| Campo | Tipo | Nulo | Notas |
|---|---|---|---|
| id | bigint | no | identidad; parte de la llave primaria |
| occurred_at | timestamptz | no | parte de la llave primaria y **columna de partición** |
| event_id | uuid (`event`) | no | `PROTECT` en Django; en PostgreSQL sin llave foránea en la base |
| fingerprint | varchar(64) | no | |
| source | varchar(100) | no | nombre de la fuente |
| payload | jsonb | no | |
| ingestion_key | varchar(100) | no | vacío si la fuente no la envía; sin restricción única |
| received_at | timestamptz | no | |
| match_kind | varchar(8) | no | `NEW` (creó el evento), `EXACT` (misma huella) o `FUZZY` (similitud) |
| similarity | float8 | sí | puntaje Jaro-Winkler cuando `match_kind = FUZZY` |

- **Llave primaria** (`id`, `occurred_at`): TimescaleDB exige que incluya la columna de
  partición. El modelo de Django sigue usando `id`.
- **Índices:** (`fingerprint`, `occurred_at` descendente) y (`event_id`, `occurred_at` descendente).
- **Sin llave foránea hacia `event` en PostgreSQL:** TimescaleDB la copiaría a cada chunk nuevo
  bloqueando `event`, y con registros simultáneos eso terminaba en *deadlock*. Django sigue
  aplicando `PROTECT`.
- **Retención:** `EVENT_OCCURRENCE_RETENTION_DAYS` (90 días por defecto, `0` = sin límite); se
  cambia con `manage.py set_occurrence_retention`. Ninguna política de recurrencia puede tener una
  ventana T mayor.
- **Idempotencia por `ingestion_key`:** el registro busca la clave en las ocurrencias y en
  `event.payload._ingestion_key`. Las claves de ocurrencias que la retención ya borró no se
  reconocen.
- Rollback, efectos al desplegar y cómo verificarlo: [Ocurrencias en TimescaleDB y retención](../README.md#ocurrencias-en-timescaledb-y-retención).

### `event_history`
Bitácora de cambios, solo de inserción. API: `GET /events/{id}/history`.

| Campo | Tipo | Nulo | Notas |
|---|---|---|---|
| id | bigint PK | no | |
| event_id | uuid FK `event` | no | |
| changed_at | timestamptz | no | |
| change_type | varchar(20) | no | `ChangeType` |
| actor_type | varchar(10) | no | `USER`, `SYSTEM` o `RULE` |
| actor_ref | varchar(64) | no | `sub` del JWT en las acciones de usuario (vacío si fue anónima), el código de la regla o el proceso (`dedup`, `access`) |
| from_state / to_state | varchar(12) | no | vacíos si el cambio no es de estado |
| field_name | varchar(60) | no | campo modificado |
| old_value / new_value | jsonb | sí | |
| description | text | no | |
| rule_code | varchar(20) | no | por ejemplo `R6` |
| metadata | jsonb | no | datos extra, como el destino de la regla 2 |

Índice: (`event_id`, `changed_at` descendente).

### `event_routing`
Decisión de destino de las reglas y su entrega al servicio destino.

| Campo | Tipo | Nulo | Notas |
|---|---|---|---|
| id | bigint PK | no | |
| event_id | uuid FK `event` | no | |
| destination | varchar(15) | no | `Destination` |
| rule_code | varchar(20) | no | regla aplicada (`R1`…`R9`) |
| status | varchar(10) | no | `PENDING` (por entregar o reintentando), `SENT` (entregado) o `TRIAGE` (espera triage manual) |
| remote_id | varchar(64) | no | ID que devolvió el servicio destino; vacío hasta entregar |
| attempts | integer | no | intentos de entrega |
| last_error | text | no | último error de entrega |
| last_attempt_at / sent_at | timestamptz | sí | |
| created_at / updated_at | timestamptz | no | |

Restricción: único (`event_id`, `destination`). Índice: (`status`, `last_attempt_at`). Lo
reintenta `manage.py retry_routing` ([runbook](runbook-events.md)).

### `event_kb_response`
Auto-respuesta de la regla 2 con un artículo de la KB y el resultado de su encuesta. Eventos no
guarda artículos: consulta la API de la KB y conserva una instantánea de lo que mostró.

| Campo | Tipo | Nulo | Notas |
|---|---|---|---|
| id | bigint PK | no | |
| event_id | uuid FK `event` | no | único: una auto-respuesta por evento |
| article_ref | varchar(64) | no | ID del artículo en la KB, sin llave foránea |
| article_title | varchar(200) | no | instantánea |
| author_ref | varchar(64) | no | autor de la solución: destino `SOLUTION_AUTHOR` de la regla 2 |
| solution | text | no | contenido mostrado al usuario |
| status | varchar(20) | no | `KbResponseStatus`; `AWAITING_FEEDBACK` hasta que responde la encuesta o vence |
| responded_at | timestamptz | no | cuándo se mostró la solución |
| survey_expires_at | timestamptz | no | `responded_at` + `KB_SURVEY_TIMEOUT_HOURS` |
| answered_at | timestamptz | sí | cuándo respondió la encuesta |
| usage_registered_at | timestamptz | sí | cuándo se registró el uso en la KB |
| usage_error | varchar(200) | no | error al registrar el uso, si lo hubo |

Índice: (`status`, `survey_expires_at`).

### `event_notification`
Avisos in-app al responsable cuando se asigna un evento. API: `/events/notifications`.

| Campo | Tipo | Nulo | Notas |
|---|---|---|---|
| id | uuid PK | no | |
| event_id | uuid FK `event` | no | |
| recipient_ref | varchar(64) | sí | `sub` del destinatario; nulo = aviso de auditoría sin destinatario |
| state | varchar(12) | no | estado del evento al notificar |
| response_due_at / resolution_due_at | timestamptz | no | vencimientos SLA al notificar |
| created_at | timestamptz | no | |
| read_at | timestamptz | sí | nulo = no leída |

Índices: (`recipient_ref`, `created_at` descendente) y (`recipient_ref`, `read_at`).

### `outbox_message`
Patrón *outbox*: el mensaje se guarda en la misma transacción que el evento y se publica después.

| Campo | Tipo | Nulo | Notas |
|---|---|---|---|
| id | uuid PK | no | también es el `id` del sobre y la clave de idempotencia (`Nats-Msg-Id`, `Idempotency-Key`) |
| aggregate_id | uuid | no | el `event.id`, sin llave foránea |
| message_type | varchar(80) | no | `event.state_changed`, `event.routed`, `event.threshold_reached` |
| version | smallint | no | versión del payload; `1` por defecto |
| subject | varchar(120) | no | por ejemplo `events.state_changed` o `events.routed.<destino>` |
| payload | jsonb | no | conforme a `contracts/messages/` |
| occurred_at | timestamptz | no | cuándo ocurrió el hecho (el `timestamp` del sobre es cuándo se publica) |
| correlation_id | uuid | sí | `X-Correlation-ID` de la petición que lo originó |
| status | varchar(10) | no | `PENDING`, `PUBLISHED` o `FAILED` |
| attempts | integer | no | intentos de publicación |
| next_attempt_at | timestamptz | no | siguiente intento (espera exponencial tras una falla permanente) |
| last_error | text | no | último error de publicación |
| created_at / published_at | timestamptz | no / sí | |

Índices: (`status`, `next_attempt_at`) y (`aggregate_id`, `created_at`). Funcionamiento y
reintentos: [`outbox.md`](outbox.md) y el [runbook](runbook-events.md).

### `processed_access_message`
Idempotencia del consumidor de eventos de Accesos: un mensaje del stream `ACCESS` se procesa una
sola vez.

| Campo | Tipo | Nulo | Notas |
|---|---|---|---|
| id | uuid PK | no | `id` del sobre recibido |
| message_type | varchar(80) | no | `access.login.exitoso`, `access.login.fallido`, `access.cuenta.bloqueada` o `access.password.cambiada` |
| login_group_key | varchar(64) | no | hash del identificador y la IP para agrupar logins fallidos; vacío en otros mensajes |
| occurred_at | timestamptz | no | |
| processed_at | timestamptz | no | |
| event_id | uuid FK `event` | sí | evento que generó o actualizó; `SET_NULL` |

Índice: (`message_type`, `login_group_key`, `occurred_at`).

### `events_accessloginfailuregroup`
Fila de bloqueo por grupo de logins fallidos (hash del identificador y la IP), para contar fallos
concurrentes sin crear eventos duplicados.

| Campo | Tipo | Nulo | Notas |
|---|---|---|---|
| key | varchar(64) PK | no | |
| created_at | timestamptz | no | |

## 7. Migraciones

| Migración | Qué hace |
|---|---|
| `0001_timescaledb_extension` | Crea la extensión `timescaledb` (no hace nada en SQLite) |
| `0002_initial` | `business_service`, `event_source`, `priority_matrix`, `sla_policy`, `event` y `event_history` |
| `0003_priority_modifier` / `0003_recurrence_policy` | `priority_modifier` y `recurrence_policy` |
| `0004_outbox_message` | `outbox_message`; además une las dos `0003` |
| `0005_add_event_occurrence` | `event_occurrence` |
| `0006_accessloginfailuregroup_processedaccessmessage` | `processed_access_message` y `events_accessloginfailuregroup` |
| `0006_eventrouting` / `0007_merge_…` | `event_routing` y la unión de las dos ramas `0006` |
| `0008_eventnotification` | `event_notification` |
| `0009_kb_auto_response` | `event_kb_response` |
| `0010_event_base_priority` | `event.base_priority` |
| `0011_event_recurrence_…` | Copia de la política en `event.recurrence_*` y unicidad del alcance de `recurrence_policy` |
| `0012_recurrence_action_preserve_behavior` | Pasa a `CREATE_PROBLEM` las políticas que existían con `WATCH_ALERT` |
| `0013_event_occurrence_hypertable` | Convierte `event_occurrence` en hypertable y aplica la retención (solo PostgreSQL) |
| `0014_event_source_api_key_unique` | Único parcial sobre `event_source.api_key_hash` |
| `0015_recurrence_seed_create_problem` | Pasa a `CREATE_PROBLEM` la política sembrada que nadie editó |

Una migración ya fusionada no se edita: los cambios van en una migración nueva.

### Ejecución local y verificación (fase 1)

Todos los comandos se ejecutan en `services/events/`, salvo los de `podman compose`, que se ejecutan en la raíz del repositorio.

#### 1. Preparar el entorno

```bash
make setup        # crea .env desde .env.example e instala dependencias (con uv, o venv + pip si no hay uv)
make help         # lista todos los comandos
```

#### 2. Calidad de código y chequeos (sin base de datos)

```bash
make lint                                                  # ruff check + ruff format --check
uv run python manage.py check                              # "System check identified no issues"
uv run python manage.py makemigrations --check --dry-run   # "No changes detected": los modelos y las migraciones coinciden
```

Si no usas uv, quita el prefijo `uv run`.

#### 3. Pruebas

```bash
make test                                   # pytest con cobertura
uv run pytest -q -rs                        # además muestra el motivo de las pruebas saltadas
uv run pytest tests/test_rules.py --collect-only -q | tail -5   # cuántos casos de las 9 reglas hay
```

- `tests/test_health.py` debe quedar en verde.
- `tests/test_rules.py` contiene las 9 reglas de destino como pruebas parametrizadas (TDD). Las 9 reglas ya están implementadas y ninguna prueba queda marcada como `xfail`.
- Sin `DATABASE_URL` las pruebas usan SQLite. Para repetirlas contra PostgreSQL/TimescaleDB, sigue el paso 4 y vuelve a ejecutar `make test`.
#### 4. Base de datos (PostgreSQL + TimescaleDB)

Desde la raíz del repositorio:

```bash
podman compose -f platform/deploy/local/compose.yaml config --services   # confirma el nombre del servicio (events-db)
podman compose -f platform/deploy/local/compose.yaml up -d events-db
podman ps --format '{{.Names}}  {{.Status}}'                              # debe mostrar Up (healthy)
```

En `services/events/.env` descomenta o define:

```bash
DATABASE_URL=postgresql://events:events@127.0.0.1:5441/events
```

#### 5. Migraciones

```bash
make migrate                                          # aplica las migraciones
make seed                                             # valores por defecto: matriz, modificadores, SLA y umbral (manage.py seed_defaults)
uv run python manage.py showmigrations events         # todas con [X]
uv run python manage.py makemigrations --check --dry-run   # sigue sin cambios
```

Verifica en la base de datos:

```bash
podman exec -it <contenedor-bd> psql -U events -d events -c "\dx"          # debe listar timescaledb
podman exec -it <contenedor-bd> psql -U events -d events -c "\dt"          # tablas de events + las de Django
podman exec -it <contenedor-bd> psql -U events -d events -c "\d event"     # revisa closed_at (nulo), índices y llaves foráneas
```

El nombre real del contenedor aparece en `podman ps`.

> **Si cambiaste migraciones que ya habías aplicado**, la base queda inconsistente. Reinicia el volumen (borra los datos locales de **todos** los servicios del compose):
> `podman compose -f platform/deploy/local/compose.yaml down -v` y vuelve a ejecutar `make migrate`.
> Nunca edites una migración que ya esté fusionada en `develop`: crea una nueva con `make makemigrations`.

Prueba de la restricción de deduplicación (un solo evento abierto por huella):

```bash
uv run python manage.py shell -c "
from django.db import IntegrityError, transaction
from events.models import Event
Event.objects.create(origin='SYSTEM', event_type='EXCEPTION', title='a', message='x', fingerprint='f'*64)
try:
    with transaction.atomic():
        Event.objects.create(origin='SYSTEM', event_type='EXCEPTION', title='b', message='x', fingerprint='f'*64)
    print('ERROR: permitió un duplicado abierto')
except IntegrityError:
    print('OK: rechaza el duplicado abierto')
Event.objects.filter(fingerprint='f'*64).delete()
"
```

#### 6. Health checks

```bash
make run                                          # servidor en http://localhost:8001 (aplica migraciones al arrancar)
```

En otra terminal:

```bash
curl -i http://localhost:8001/health/live         # 200
curl -i http://localhost:8001/health/ready        # 200 con la BD arriba
podman stop <contenedor-bd>
curl -i http://localhost:8001/health/ready        # 503: demuestra que verifica la BD
podman start <contenedor-bd>
```

#### 7. Admin de Django

```bash
uv run python manage.py createsuperuser
```

Entra a <http://localhost:8001/admin/>. Deben verse los modelos registrados (servicios, políticas de SLA, matriz de prioridad, fuentes, eventos e historial). Crea un evento y confirma que nace en estado **Nuevo** y con `closed_at` vacío.

#### 8. Imagen de contenedor y stack completo

```bash
make build                                                        # imagen ghcr.io/help-chair/hc-events:dev (Podman)
podman compose -f platform/deploy/local/compose.yaml up -d --build events    # desde la raíz
curl -i http://localhost:8001/health/ready
podman compose -f platform/deploy/local/compose.yaml down
```

#### Checklist de la puerta de salida de la fase 1

| Entregable | Cómo comprobarlo |
|---|---|
| Proyecto Django + DRF con ajustes por entorno | `make run`, `manage.py check` |
| Conexión a su PostgreSQL y migración inicial aplicada | Pasos 4 y 5 |
| `/health/live` y `/health/ready` (este verifica la BD) | Paso 6 (503 con la BD detenida) |
| `Dockerfile` (no root, gunicorn) y `Makefile` | `make build`, `make lint test` |
| `.env.example`, ruff + pre-commit, pytest con una prueba pasando | Pasos 1 a 3 |
| Modelo de datos y diagrama entidad-relación | `docs/README.md` y migraciones |
| Las 9 reglas como pruebas parametrizadas | `tests/test_rules.py` |
| Borrador OpenAPI y esquema del mensaje común | `contracts/events/openapi.yaml`, `contracts/messages/` (`make openapi`) |

### Prioridad de eventos

La prioridad (P1 a P4) se calcula al registrar un evento en `events/priority.py`, en dos pasos:

1. **Base:** la matriz impacto × urgencia (`PriorityMatrix`, tabla `priority_matrix`) da la prioridad base. Si el evento no trae impacto **y** urgencia, queda sin prioridad.
2. **Modificadores:** cada modificador activo (`PriorityModifier`, tabla `priority_modifier`) cuya condición se cumple suma `levels_delta` niveles (`+1` sube de P3 a P2; `-1` baja de P2 a P3). Los niveles se acumulan y el resultado se limita al rango P1–P4.

| `condition_field` | `condition_value` | Se cumple cuando |
|---|---|---|
| `SERVICE_IMPORTANCE` | `CRITICAL`, `HIGH`, `MEDIUM`, `LOW` | la importancia del servicio afectado es ese valor |
| `EVENT_CATEGORY` | `SECURITY`, `REQUEST`, `FAILURE`, `CHANGE`, `GENERAL` | la categoría del evento es ese valor |
| `EVENT_TYPE` | `INFORMATION`, `WARNING`, `EXCEPTION` | el tipo del evento es ese valor |
| `OCCURRENCE_COUNT` | entero mayor que cero | `occurrence_count >= condition_value` |

- **Importancia por empresa:** cada empresa tiene su propia BD, así que la importancia de cada servicio (`BusinessService.importance`), la matriz y los modificadores son propios de la empresa. La importancia y la matriz se editan por la API (`/services` y `/priority-matrix`, con `empresa:configurar`); los modificadores, desde `/admin/`.
- **Recurrencia:** al deduplicar un evento abierto, la prioridad se recalcula con el nuevo `occurrence_count`; si cambia, se registra un `PRIORITY_CHANGE` en el historial con el valor anterior y el nuevo.
- **Trazabilidad:** el historial guarda en `metadata.priority` la base, la prioridad final, los niveles y los códigos de los modificadores aplicados.
- **Validación:** `levels_delta` va de `-3` a `3` y no puede ser `0`; `condition_value` debe ser válido para su `condition_field`.
- **Detalle:** `GET /api/v1/events/{id}` devuelve `priority` junto con `service.importance`.

**Valores por defecto (`make seed` o `manage.py seed_defaults`):**

| Impacto \ Urgencia | `HIGH` | `MEDIUM` | `LOW` |
|---|---|---|---|
| `HIGH` | P1 | P2 | P3 |
| `MEDIUM` | P2 | P3 | P4 |
| `LOW` | P3 | P4 | P4 |

| Modificador | Condición | Niveles |
|---|---|---|
| `servicio-critico` | `SERVICE_IMPORTANCE = CRITICAL` | `+1` |
| `servicio-baja-importancia` | `SERVICE_IMPORTANCE = LOW` | `-1` |
| `recurrencia-10` | `OCCURRENCE_COUNT >= 10` | `+1` |

| SLA global | Respuesta | Resolución |
|---|---|---|
| P1 | 15 min | 240 min (4 h) |
| P2 | 30 min | 480 min (8 h) |
| P3 | 120 min (2 h) | 1440 min (24 h) |
| P4 | 480 min (8 h) | 4320 min (72 h) |

| Umbral de recurrencia | Tipo | Valor |
|---|---|---|
| Reglas 3 y 7 (alerta y envío a Problemas) | `WARNING`, sin categoría ni servicio | `EVENT_THRESHOLD_DEFAULT` veces en `EVENT_WINDOW_DAYS_DEFAULT` días (3 en 7), acción `CREATE_PROBLEM` |

- Los SLA son 24×7 (`uses_business_hours = false`) y se cuentan en minutos corridos desde `first_seen_at`.
- La siembra es idempotente: solo crea lo que falta y no pisa la configuración de la empresa. `seed_defaults --reset` restablece las filas sembradas sin borrar las que agregó la empresa. Detalle en [`README.md`](../README.md#valores-por-defecto-de-la-empresa-seed_defaults).
- `seed_priority` sigue disponible y siembra solo la matriz y los modificadores; `seed_defaults` lo ejecuta.
- Pruebas: `tests/test_priority.py` (tabla de casos del cálculo, límites P1–P4, validación, siembra e integración con el registro y el detalle) y `tests/test_seed_defaults.py` (siembra completa, idempotencia y `--reset`).

### Mock del contrato OpenAPI (Prism)

Los demás equipos (Frontend, Peticiones, Incidencias, Problemas y Accesos) pueden trabajar contra Eventos **sin esperar la implementación**: Prism lee `contracts/events/openapi.yaml` y responde con los ejemplos del contrato, validando además lo que recibe (401 sin token, 422 con cuerpo inválido). No usa base de datos ni el servicio Django.

#### 1. Levantar el mock con Podman (sin instalar nada en el host)

Funciona desde cualquier carpeta del repositorio:

```bash
podman run --rm -it --name hc-events-mock -p 8011:4010 \
  -v "$(git rev-parse --show-toplevel)/contracts/events/openapi.yaml:/spec/openapi.yaml:ro,Z" \
  docker.io/stoplight/prism:4 mock -h 0.0.0.0 /spec/openapi.yaml
```

| Opción | Para qué sirve |
|---|---|
| `--rm` | Elimina el contenedor al detenerlo |
| `-it` | TTY interactiva: `Ctrl + C` detiene el mock limpiamente |
| `--name hc-events-mock` | Nombre fijo para detenerlo fácilmente |
| `-p 8011:4010` | Expone el puerto interno de Prism (4010) en el `8011` del host |
| `-v ...:ro,Z` | Monta el contrato de solo lectura; `Z` aplica la etiqueta de SELinux (Fedora) |
| `-h 0.0.0.0` | Prism escucha en todas las interfaces dentro del contenedor |
| `docker.io/stoplight/prism:4` | Nombre completo de la imagen: evita que Podman pregunte de qué registro descargarla |

Sin contenedores (requiere Node.js), desde `services/events`:

```bash
npx @stoplight/prism-cli mock ../../contracts/events/openapi.yaml -p 8011
```

El mock queda en `http://127.0.0.1:8011`. **Las rutas no llevan el prefijo `/api/events/v1`** (por ejemplo, `/events`, no `/api/events/v1/events`).

#### 2. Probarlo con `curl` (en otra terminal)

Usa `127.0.0.1` y `-4` para evitar problemas con IPv6 (`::1`) en Podman rootless.

```bash
B=http://127.0.0.1:8011
H='Authorization: Bearer x'

# Evento nuevo (201). Sin "Prefer" responde 200 (el caso "duplicado"): ver la nota de abajo
curl -i -4 -X POST $B/events -H "$H" -H 'Content-Type: application/json' \
  -H 'Prefer: code=201' -d '{"origin":"USER","title":"t","message":"m"}'

# Lista y detalle
curl -i -4 "$B/events?state=NEW&limit=5" -H "$H"
curl -i -4 $B/events/7c9e6679-7425-40de-944b-e07fc1f90ae7 -H "$H"

# Transición inválida simulada (409)
curl -i -4 -X POST $B/events/7c9e6679-7425-40de-944b-e07fc1f90ae7/transitions \
  -H "$H" -H 'Content-Type: application/json' -H 'Prefer: code=409' -d '{"to_state":"IN_PROGRESS"}'

# El mock valida la entrada
curl -i -4 -X POST $B/events -H "$H" -H 'Content-Type: application/json' -d '{"origin":"USER","title":"t"}'   # 422 (falta message)
curl -i -4 $B/services                                                                                       # 401 (sin token)
```

**Cómo elige Prism la respuesta:**
- Por defecto devuelve el código **2xx más bajo** del contrato. Para `POST /events` es el `200` (evento duplicado); usa `-H 'Prefer: code=201'` para el evento nuevo.
- `-H 'Prefer: code=<código>'` fuerza cualquier otra respuesta definida (409, 404, 403…).
- Devuelve los `example` del contrato; donde no hay ejemplo genera datos de relleno (`"string"`).
#### 3. Revisar la cabecera `sl-violations`

Prism añade `sl-violations` cuando su respuesta **no cumple el esquema del propio contrato**. Con el contrato actual no debe aparecer:

```bash
curl -si -4 -X POST $B/events -H "$H" -H 'Content-Type: application/json' -H 'Prefer: code=201' \
  -d '{"origin":"USER","title":"t","message":"m"}' | grep -i '^sl-violations' || echo "sin violaciones"
```

Si aparece, hay un defecto en el contrato. Caso típico: un campo que puede ser `null` (por ejemplo `closure_code`) declarado con `allOf` + `nullable: true`, que en OpenAPI 3.0 **no** admite `null`. Se declara con un enum que incluya `null` (`ClosureCodeNullable`, `PriorityNullable`…). `tests/test_contracts.py` lo vigila.

#### 4. Detener el mock

- `Ctrl + C` en la terminal donde corre.
- Si quedó en segundo plano o suspendido: `podman stop hc-events-mock`.
#### 5. Usarlo desde otros servicios y desde el Frontend

- **Servicios:** apunta el cliente HTTP de pruebas a `http://127.0.0.1:8011` (sin el prefijo `/api/events/v1`).
- **Frontend:** el proxy de desarrollo (`/api/events`) reenvía sin reescribir rutas y solo el gateway tiene una opción para quitar el prefijo (`VITE_GATEWAY_MOCK`). Mientras no exista una equivalente para Eventos, llama al mock directamente.
#### 6. Validar el contrato

```bash
cd services/events
uv run openapi-spec-validator ../../contracts/events/openapi.yaml   # debe imprimir: ...openapi.yaml: OK
make test                                                            # incluye tests/test_contracts.py
```

#### Problemas frecuentes

| Síntoma | Causa y solución |
|---|---|
| Podman pregunta de qué registro descargar la imagen | Usa el nombre completo `docker.io/stoplight/prism:4` |
| `permission denied` al leer `/spec/openapi.yaml` | Falta `:Z` en el volumen (SELinux) |
| `curl: (7)` o `(56)` sin respuesta | Usa `127.0.0.1` y `-4` en lugar de `localhost` |
| `address already in use` | Cambia el puerto del host: `-p 8012:4010` |
| 404 en `/api/events/v1/events` | El mock no usa el prefijo: llama a `/events` |
| El mock no refleja mis cambios al contrato | Prism no recarga el archivo: detén el mock y vuelve a levantarlo |

---

## English

### Data model

Sections 3 to 7 above are the source of truth for the data model: the Mermaid ER diagram
(rendered by GitHub), delete rules, enums, the data dictionary and the migrations list. Table,
column and enum names are the same in English in code and SQL; only the notes are in Spanish.
`event_occurrence` is a TimescaleDB hypertable (7-day chunks, `EVENT_OCCURRENCE_RETENTION_DAYS`
retention, no database foreign key to `event`); `outbox_message.aggregate_id` is a logical
reference to `event.id` without a foreign key.

### Running locally and verifying (phase 1)

Run everything inside `services/events/`, except the `podman compose` commands, which run from the repository root.

```bash
make setup                                                  # creates .env and installs dependencies (uv, or venv + pip)
make lint && make test                                      # ruff + pytest
uv run python manage.py check
uv run python manage.py makemigrations --check --dry-run    # "No changes detected"

# database (PostgreSQL + TimescaleDB), from the repo root
podman compose -f platform/deploy/local/compose.yaml up -d events-db
# in services/events/.env:  DATABASE_URL=postgresql://events:events@127.0.0.1:5441/events

make migrate && uv run python manage.py showmigrations events
make run                                                    # http://localhost:8001
curl -i http://localhost:8001/health/live                   # 200
curl -i http://localhost:8001/health/ready                  # 200 with the DB up, 503 with the DB stopped
```

- Without `DATABASE_URL` the tests use SQLite; repeat `make test` against PostgreSQL after starting `events-db`.
- If you changed migrations you had already applied, reset the volume: `podman compose -f platform/deploy/local/compose.yaml down -v`, then `make migrate`.
- Never edit a migration that is already merged into `develop`; create a new one with `make makemigrations`.
- Admin: `uv run python manage.py createsuperuser`, then <http://localhost:8001/admin/>.
- Image: `make build` (Podman) and `podman compose -f platform/deploy/local/compose.yaml up -d --build events`.

### OpenAPI contract mock (Prism)

Other teams can work against Events **without waiting for the implementation**: Prism reads `contracts/events/openapi.yaml`, answers with the contract's examples and validates what it receives (401 without a token, 422 for an invalid body). No database, no Django service.

```bash
# from anywhere inside the repository
podman run --rm -it --name hc-events-mock -p 8011:4010 \
  -v "$(git rev-parse --show-toplevel)/contracts/events/openapi.yaml:/spec/openapi.yaml:ro,Z" \
  docker.io/stoplight/prism:4 mock -h 0.0.0.0 /spec/openapi.yaml

# without containers (Node.js), from services/events
npx @stoplight/prism-cli mock ../../contracts/events/openapi.yaml -p 8011
```

- The mock listens on `http://127.0.0.1:8011`; **routes have no `/api/events/v1` prefix** (`/events`).
- `Z` applies the SELinux label (Fedora); use the full image name `docker.io/stoplight/prism:4` so Podman does not prompt for a registry.
- Prism returns the **lowest 2xx** by default: `POST /events` answers `200` (duplicate); add `-H 'Prefer: code=201'` for a new event. `Prefer: code=<n>` forces any other documented response.
- Test with `curl -i -4 http://127.0.0.1:8011/events -H 'Authorization: Bearer x'`.
- The `sl-violations` response header means the mock response does not match the contract's own schema; it must not appear. A nullable field declared with `allOf` + `nullable: true` is the typical cause (OpenAPI 3.0 rejects `null` there): use an enum that includes `null`.
- Stop with `Ctrl + C` or `podman stop hc-events-mock`. Prism does not reload the file: restart it after editing the contract.
- Validate the contract: `uv run openapi-spec-validator ../../contracts/events/openapi.yaml` and `make test`.
