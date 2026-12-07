# Pruebas de carga y consultas de Eventos

## Alcance

Issue #338, fase 4: medir el registro concurrente de eventos repetidos y el listado del API,
reconciliar las ocurrencias persistidas y revisar los planes PostgreSQL de las consultas
críticas. El escenario k6 y la consulta de reconciliación están en
[`services/events/tests/load/`](../../services/events/tests/load/).

**No se ejecutó una prueba de carga ni `EXPLAIN ANALYZE` en este entorno.** Al 2026-12-04 no
están disponibles `k6`, `psql` ni `pg_isready`; el cliente Podman instalado no puede conectarse
a su VM/socket. La configuración de desarrollo cae en SQLite si no se define `DATABASE_URL`,
pero el archivo `services/events/db.sqlite3` encontrado está vacío (0 bytes). Además, el
arranque de `manage.py shell` no pudo continuar porque el entorno no tiene `SECRET_KEY`.
No se presentan métricas, planes ni resultados simulados. Se requiere un entorno de testing
con PostgreSQL y k6, coordinado con Plataforma si hace falta.

## Escenario k6

[`events_load.js`](../../services/events/tests/load/events_load.js):

- Escenario `constant-vus`: **50 VUs durante 2 minutos**, con hasta 30 segundos para terminar
  peticiones en curso.
- Mezcla fija por iteraciones: **4 de cada 5 (80 %) POST** y **1 de cada 5 (20 %) GET**.
  Los VUs ejecutan iteraciones sin pausa, por lo que la tasa resultante depende de la latencia.
- `setup()` crea un evento `WARNING` único por ejecución y exige HTTP `201`, estableciendo una
  ocurrencia base. Los POST concurrentes conservan el contenido que define la huella y usan
  `ingestion_key` único por VU/iteración; deben responder HTTP `200` con el mismo ID.
- Los GET listan eventos abiertos del servicio demo con `limit=50`, `offset=0` y orden
  `-created_at`, y deben responder HTTP `200`.
- Métricas separadas: p95 y tasa de errores de registro y de listado. Los umbrales configurados
  en k6 son p95 < 300 ms y errores < 1 % para cada operación. La issue los define como metas
  orientativas; los resultados deben interpretarse con los recursos y configuración reales.
- `BASE_URL` puede apuntar al API versionado (por defecto `http://127.0.0.1:8001/api/v1`);
  `RUN_ID` es obligatorio y solo acepta letras ASCII, números y guiones. `AUTH_TOKEN` es
  opcional y nunca se escribe en el resumen. `SERVICE_CODE`, `SOURCE_NAME` y `SUMMARY_FILE`
  permiten ajustar el catálogo y el archivo de resumen.
- El archivo JSON `load-summary-<RUN_ID>.json` registra aceptaciones de POST de carga y
  métricas resumidas. El POST inicial de `setup()` queda fuera de `accepted_registration_posts`
  y se cuenta como una ocurrencia base.

## Ejecución reproducible

Ejecutar desde `services/events` y únicamente contra una base de pruebas dedicada; no apuntar
k6 ni las consultas de diagnóstico a producción. La base requiere migraciones, `seed_demo`,
servicio Events accesible, y un `DATABASE_URL` PostgreSQL válido para la reconciliación SQL.

### PowerShell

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

### Bash

```bash
uv run python manage.py migrate --noinput
uv run python manage.py seed_demo
export BASE_URL=http://127.0.0.1:8001/api/v1
export RUN_ID="load-$(date -u +%Y%m%dT%H%M%SZ)-$(openssl rand -hex 4)"
# Opcional: export AUTH_TOKEN='<JWT de testing>'
k6 run tests/load/events_load.js
accepted_posts="$(node -p "require('./load-summary-${RUN_ID}.json').accepted_registration_posts")"
psql "$DATABASE_URL" -v "run_id=$RUN_ID" -v "accepted_posts=$accepted_posts" \
  -f tests/load/reconcile_events_load.sql
```

No reutilizar `RUN_ID`: `setup()` debe recibir `201`; si el ID ya existe, el script falla antes
de iniciar la carga. No activar ni desactivar el worker/outbox solo para mejorar las cifras sin
registrarlo; anotar `ROUTING_DISPATCH_MODE` y demás configuración del entorno en los resultados.

### Reconciliación de ocurrencias

`reconcile_events_load.sql` es de solo lectura y devuelve:

- el `occurrence_count` del evento;
- el número real de filas `event_occurrence` asociadas al `RUN_ID`;
- si ambas cantidades coinciden;
- si el total persistido equivale a `1 + accepted_registration_posts` (la fila de `setup()` más
  los POSTs de carga que obtuvieron HTTP `200` y el mismo ID).

Debe devolverse exactamente una fila y las dos columnas booleanas deben ser `true`. Un resultado
vacío o `false` requiere investigar; no se debe declarar que no hubo pérdida. Una respuesta
fallida con escritura posiblemente confirmada también hará visible la discrepancia para que se
analice como resultado ambiguo, no se descarte.

## Consultas críticas e índices revisados

Código revisado: `events/views/events.py`, `events/pagination.py`,
`events/services/deduplication.py`, `events/services/registration.py` y
`events/models/event.py`. El listado usa `select_related("service")`,
`prefetch_related("routings")`, filtros y orden admitidos por el contrato, y paginación
`LimitOffsetPagination` (por defecto 50, máximo 200). La paginación también calcula el total;
`search` usa `icontains` en título/mensaje. `similar_event_count` cuenta ocurrencias por huella y
`occurred_at` dentro de la ventana, y se consulta para el conteo actual y el anterior en warnings.
La deduplicación exacta consulta eventos no terminales por huella y bloquea la fila con
`select_for_update()`. El incremento de ocurrencias se realiza dentro de una transacción; la
restricción única parcial protege la carrera al crear el primer evento.

Índices definidos actualmente en los modelos/migraciones:

| Tabla | Índice/constraint | Columnas/condición |
|---|---|---|
| `event` | `ix_event_state` | `state` |
| `event` | `ix_event_state_priority` | `(state, priority)` |
| `event` | `ix_event_service_state` | `(service_id, state)` |
| `event` | `ix_event_assignee_state` | `(assigned_to_ref, state)` |
| `event` | `ix_event_created_desc` | `(created_at DESC)` |
| `event` | `uq_event_open_fingerprint` | Único parcial por `fingerprint` para estados no terminales |
| `event_occurrence` | `ix_occ_fp_time` | `(fingerprint, occurred_at DESC)` |
| `event_occurrence` | `ix_occ_event_time` | `(event_id, occurred_at DESC)` |

Además existen los índices de PK y los creados automáticamente para claves foráneas. La
existencia de un índice no demuestra que PostgreSQL lo elija. No se agregó ningún índice:
primero deben capturarse planes con datos representativos y evaluarse su costo/beneficio. En
particular, el listado ordenado por `last_seen_at`, `priority` o `resolution_due_at`, la
búsqueda `icontains` y la selección de candidatos difusos pueden tener perfiles distintos de
la consulta de orden `created_at`.

## SQL para PostgreSQL de pruebas

Usar valores que existan en el conjunto cargado (`fingerprint` para el evento repetido) y un
entorno de testing con volumen representativo. Comparar los planes con las consultas ORM reales
y conservar íntegro el resultado de `EXPLAIN (ANALYZE, BUFFERS)`.

Listado equivalente al filtro usado en k6 y consulta de conteo de la paginación:

```sql
EXPLAIN (ANALYZE, BUFFERS)
SELECT e.id, e.created_at, e.state, e.priority, e.service_id
FROM event AS e
JOIN business_service AS service ON service.id = e.service_id
WHERE service.code = 'demo-platform-core'
  AND e.state NOT IN ('CLOSED', 'REJECTED', 'CANCELLED')
ORDER BY e.created_at DESC
LIMIT 50 OFFSET 0;

EXPLAIN (ANALYZE, BUFFERS)
SELECT COUNT(*)
FROM event AS e
JOIN business_service AS service ON service.id = e.service_id
WHERE service.code = 'demo-platform-core'
  AND e.state NOT IN ('CLOSED', 'REJECTED', 'CANCELLED');
```

El listado también prefetch-ea `event_routing` para los IDs de la página. Para analizar esa
consulta, sustituir el comentario por IDs devueltos en la página:

```sql
EXPLAIN (ANALYZE, BUFFERS)
SELECT *
FROM event_routing
WHERE event_id IN ('00000000-0000-4000-8000-000000000001'::uuid);
```

Reemplazar el UUID de ejemplo por uno o más IDs de la página real antes de ejecutar.

Conteo de `similar_event_count` (N y T salen de la política aplicable):

```sql
EXPLAIN (ANALYZE, BUFFERS)
SELECT COUNT(*)
FROM event_occurrence
WHERE fingerprint = 'FINGERPRINT_DE_PRUEBA'
  AND occurred_at >= now() - make_interval(days => 7);
```

Búsqueda exacta del evento abierto:

```sql
BEGIN;
EXPLAIN (ANALYZE, BUFFERS)
SELECT id
FROM event
WHERE fingerprint = 'FINGERPRINT_DE_PRUEBA'
  AND state NOT IN ('CLOSED', 'REJECTED', 'CANCELLED')
LIMIT 1
FOR UPDATE;
ROLLBACK;
```

La última consulta adquiere un row lock durante la transacción: ejecutarla solo en la base
dedicada y sin carga activa; `ROLLBACK` libera el lock. Aunque los ejemplos son SELECT, `ANALYZE`
ejecuta efectivamente cada consulta. No usar estos comandos en producción. Si el escenario
habilita fuzzy matching, medir también su SELECT de candidatos con filtros de tipo, origen,
categoría, fuente, servicio, `last_seen_at` y estados no terminales.

## Registro de ejecución

| Fecha | Entorno/commit | k6 / PostgreSQL | VUs × duración | Mezcla POST/GET | POST aceptados / ocurrencias persistidas | p95 POST / GET | Errores POST / GET | Planes EXPLAIN |
|---|---|---|---|---|---|---|---|---|
| Pendiente | Entorno local actual no disponible | k6 y PostgreSQL/psql no disponibles | No ejecutado | Configurado 80/20 en el script | Pendiente | Pendiente | Pendiente | Pendientes |

**Acción requerida:** Plataforma debe proporcionar un entorno de testing PostgreSQL accesible
con recursos y versión registrados, y habilitar k6 en la máquina o pipeline de ejecución.
Repetir la carga de forma controlada, adjuntar resumen JSON y salida de reconciliación, ejecutar
los EXPLAIN en una copia de testing y completar esta tabla. No se recomienda decidir cambios de
índices hasta revisar esos planes.
