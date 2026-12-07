# services/incidents

[English below ↓](#english)

> Gestión de Incidencias: fallas y degradaciones de servicio. / Incident Management: service failures and degradations.

|                                         |                                                                                             |
| --------------------------------------- | ------------------------------------------------------------------------------------------- |
| **Equipo / Team**                       | Equipo 4: Gestión de Incidencias / Incident Management (@decko67, @DiegoMH890)              |
| **Práctica ITIL v4 / ITIL v4 practice** | Incident Management                                                                         |
| **Imagen / Image**                      | `ghcr.io/help-chair/hc-incidents`                                                           |
| **Contrato / Contract**                 | [`contracts/incidents/openapi.yaml`](../../contracts/incidents/openapi.yaml) (v1.0.0) |
| **Puerto / Port**                       | 8004 (BD del compose: 5444)                                                                 |

## Español

### Responsabilidad

**Hace:** registra los incidentes (algo dejó de funcionar o funciona mal), calcula su prioridad con la matriz impacto × urgencia y su SLA de resolución, los asigna, los escala (a mano o cuando vence el SLA) y lleva su ciclo de vida hasta el cierre con encuesta de satisfacción. El objetivo ITIL es **restablecer el servicio lo antes posible**.

**No hace:**

- Investigar la causa raíz → **Problemas** (consume nuestros incidentes por ID).
- Atender solicitudes donde nada está roto (p. ej. «necesito una laptop») → **Peticiones**.
- Guardar usuarios, servicios ni el SLA → **Accesos** y **Eventos**. Aquí solo se guardan sus **IDs como texto**, nunca una llave foránea entre bases de datos.
- Clasificar eventos → **Eventos** decide qué se convierte en incidente (regla 6, o regla 9 para triage manual).

### Stack tecnológico

- Python 3.12, Django 5 + Django REST Framework, drf-spectacular (OpenAPI).
- PostgreSQL 16 propia del servicio (`incidents-db`). Sin `DATABASE_URL` se usa SQLite, útil para pruebas.

### Modelo

`Incident` ([`incidents/models.py`](incidents/models.py)):

| Campo | Qué es |
|---|---|
| `id`, `code` | ID numérico y código legible (`INC-000042`) |
| `title`, `description` | Qué está fallando |
| `impact`, `urgency` | `alto`/`medio`/`bajo` y `alta`/`media`/`baja` |
| `priority` | `P1`–`P4`. **Se calcula sola**: no se puede asignar a mano |
| `status`, `status_reason` | Estado ITIL (ver abajo) y motivo del último rechazo, cancelación o reapertura |
| `resolution_notes` | Qué se hizo para restablecer el servicio |
| `support_level` | Nivel de soporte 1–3. Sube al escalar (manual o por SLA vencido) |
| `reported_by`, `reporter_email`, `assigned_to`, `assignment_group` | IDs de **Accesos** y correo de contacto opcional |
| `affected_service`, `source_event_id` | IDs de **Eventos** |
| `problem_id` | ID de **Problemas** |
| `sla_due_at`, `sla_status`, `sla_source` | Fecha objetivo, estado del SLA ahora y de dónde salió (`local` o `events`) |
| `sla_paused_at`, `sla_breached_at` | Pausa del reloj (en espera) y momento en que venció |
| `survey` | Encuesta de satisfacción (1–5), si ya se respondió |
| `created_at`, `updated_at`, `resolved_at`, `closed_at` | Fechas; las de resolución y cierre se llenan solas |

Además: `Escalation` (cada escalamiento: nivel, motivo, quién, si fue automático y cuándo se llamó), `IncidentHistory` (bitácora de cambios) y `SatisfactionSurvey`. La mensajería usa `OutboxMessage`, `ProcessedEvent`, `ReceivedEvent` y `PublishedMessage` ([`incidents/messaging/`](incidents/messaging/)).

### Matriz de prioridad (impacto × urgencia)

| Impacto \ Urgencia | Alta | Media | Baja |
|---|---|---|---|
| **Alto** | P1 Crítica | P2 Alta | P3 Media |
| **Medio** | P2 Alta | P3 Media | P4 Baja |
| **Bajo** | P3 Media | P4 Baja | P4 Baja |

Implementada en [`incidents/priority.py`](incidents/priority.py) (`calculate_priority`). Se recalcula cada vez que se guarda el incidente.

### Estados y transiciones permitidas

```
nuevo ──► asignado ──► en_proceso ⇄ en_espera
  │          │             │
  │          │             └──► resuelto ──► cerrado (final)
  │          │                     │
  │          │                     └──► reabierto ──► asignado / en_proceso
  └──────────┴──► rechazado (final) · cancelado (final; también desde en_proceso y en_espera)
```

- Para pasar a `asignado` hace falta `assigned_to`.
- Rechazar, cancelar o reabrir exige `status_reason` (400 si falta).
- `rechazado`: no era un incidente (p. ej. era una petición). `cancelado`: ya no hace falta atenderlo.
- Tabla exacta: `TRANSITIONS` en [`incidents/models.py`](incidents/models.py). Una transición no permitida responde **400**.

### SLA de resolución

[`incidents/sla.py`](incidents/sla.py). La fecha objetivo sale de:

1. **Eventos**, si el evento trae `resolution_due_at` (política de SLA del catálogo, D-11).
2. **La tabla por prioridad** en otro caso (24×7, plan B del ROADMAP): `INCIDENT_SLA_HOURS`, por omisión **P1 4 h · P2 8 h · P3 24 h · P4 72 h**.

- Si cambia la prioridad, la fecha se recalcula.
- En `en_espera` el reloj se **pausa** y al reanudar la fecha se recorre lo que duró la pausa.
- `sla_status`: `en_tiempo`, `por_vencer` (queda menos de `INCIDENT_SLA_WARNING_PERCENT`, 25 %), `vencido`, `pausado`, `cumplido`, `incumplido` o `sin_sla`.
- **Monitor** `python manage.py check_sla [--loop 60]`: avisa una vez cuando el SLA está por vencer, marca el vencimiento y, con `INCIDENT_SLA_AUTO_ESCALATE`, **escala un nivel automáticamente**. Es idempotente.

### Escalamiento

- `POST /incidents/{id}/escalate/` con `{"reason": "..."}` sube un nivel (1 → 2 → 3), mueve el grupo a `nivel-N` (si no es un grupo propio) y crea un escalamiento pendiente de llamada. 400 en nivel 3 o si está resuelto o en un estado final.
- El frontend escala cambiando `assignment_group` a `nivel-N`: también sube `support_level` y deja registro. Nunca se baja de nivel.
- `GET /escalations/?pending=true` es el panel «Escalamientos»; `POST /escalations/{id}/mark-called/` marca que ya se llamó al cargo mayor.

### Encuesta de satisfacción

`POST /incidents/{id}/survey/` con `{"rating": 1-5, "comment": "..."}`. La responde **quien reportó**, solo cuando el incidente está resuelto o cerrado y una sola vez. Si estaba resuelto, lo cierra (el usuario confirma que el servicio quedó restablecido).

### Notificaciones por correo

[`incidents/notifications.py`](incidents/notifications.py) con `send_mail` (Mailpit en local y testing):

| Cuándo | A quién |
|---|---|
| Se registra o se resuelve (con invitación a la encuesta) | `reporter_email`, si lo hay |
| Se escala (manual o automático) | `INCIDENT_ALERT_EMAILS` |
| SLA por vencer o vencido | `INCIDENT_ALERT_EMAILS` |

Se envían después del commit; un correo que falla se registra en el log y nunca rompe la operación. Sin `EMAIL_HOST` se escriben en el log.

### Autenticación y permisos

Todas las rutas `/api/incidents/v1/` exigen el **JWT de Accesos** (Bearer), verificado con su JWKS (`JWT_JWKS_URL`) o su clave pública (`JWT_PUBLIC_KEY`). Un token de otra empresa (`EMPRESA_ID`) se rechaza. Se pregunta por permiso, no por rol ([`incidents/authentication.py`](incidents/authentication.py)):

| Operación | Permiso |
|---|---|
| Listar, ver, historial y registrar | `tickets:ver`. Sin `tickets:atender` solo ve y registra lo suyo |
| Actualizar (asignar, estado, impacto…) | `tickets:atender` |
| Escalar y marcar escalamientos como llamados | `tickets:escalar` |
| Encuesta | quien reportó el incidente |

Con JWT, `changed_by` y `escalated_by` salen del token (no se pueden suplantar). El JWT se activa solo en cuanto hay una clave; `JWT_AUTH_ENABLED=false` lo apaga para desarrollo sin Accesos.

### Integración con Eventos y Problemas

- **Entrada desde Eventos:** por HTTP (`POST /incidents/` con `source_event_id`; un reintento devuelve 200 con el mismo incidente) o por NATS (`python manage.py consume_events`, subject `events.routed.incidents`). Acepta las reglas **R6** (incidente) y **R9** (triage manual). Un evento sin servicio crea el incidente igual, sin observarlo hacia Problemas.
- **Salida hacia Problemas:** cada alta con servicio afectado escribe `incident.observed` en el outbox en la misma transacción; `python manage.py publish_incident_observed [--loop 5]` lo publica en JetStream (subject `incidents.incident.observed`). Contrato: [`contracts/messages/incidents-problems/`](../../contracts/messages/incidents-problems/).
- Los esquemas del sobre y del mensaje viajan dentro del servicio ([`incidents/messaging/schemas/`](incidents/messaging/schemas/)) porque la imagen no incluye `contracts/`. Tras cambiar el contrato: `make schemas` (una prueba avisa si se separan).

### API (v1)

Base `/api/incidents/v1`. Documentación interactiva en `http://localhost:8004/api/docs/`. Contrato: [`contracts/incidents/openapi.yaml`](../../contracts/incidents/openapi.yaml) (se regenera con `make openapi`; una prueba falla si no está al día).

| Método | Ruta | Qué hace |
|---|---|---|
| `GET` | `/incidents/` | Lista paginada (50), P1 primero. Filtros: `status`, `priority`, `assigned_to`, `reported_by`, `affected_service`, `support_level`, `sla_status=vencido` |
| `POST` | `/incidents/` | Registra un incidente (`title`, `impact`, `urgency`; `reported_by` sale del token si hace falta) |
| `GET` | `/incidents/{id}/` | Detalle |
| `PATCH` | `/incidents/{id}/` | Asignar, cambiar impacto o urgencia, cambiar de estado, notas de resolución |
| `GET` | `/incidents/{id}/history/` | Historial de cambios |
| `POST` | `/incidents/{id}/escalate/` | Escalar un nivel |
| `POST` | `/incidents/{id}/survey/` | Encuesta de satisfacción |
| `GET` | `/escalations/` · `/escalations/{id}/` | Escalamientos (`pending`, `incident`) |
| `POST` | `/escalations/{id}/mark-called/` | Marcar la llamada al cargo mayor |

No hay `PUT` ni `DELETE`: un incidente no se borra, se cancela.

```bash
curl -X POST localhost:8004/api/incidents/v1/incidents/ -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"title":"No abre nómina","impact":"medio","urgency":"alta","reporter_email":"ana@empresa.com"}'
```

### Historial de cambios

Cada `PATCH`, escalamiento o acción del monitor de SLA deja una entrada por campo que cambió: quién (`changed_by`, del token; `sistema` o `sistema-sla` si fue automático), qué campo, valor anterior, valor nuevo y cuándo. `GET /incidents/{id}/history/`.

### Ejecución local

**Opción A, en contenedor con PostgreSQL** (la forma recomendada; solo necesitas Docker o Podman). Desde la raíz del repo:

```bash
docker compose -f platform/deploy/local/compose.yaml up -d --build incidents incidents-db
curl localhost:8004/health/ready          # {"status": "ok", "database": "up"}
docker compose -f platform/deploy/local/compose.yaml exec incidents python manage.py loaddata incidentes_ejemplo
docker compose -f platform/deploy/local/compose.yaml exec incidents python manage.py createsuperuser
```

Admin en `http://localhost:8004/admin/`. Con Podman, cambia `docker compose` por `podman compose`.

**Opción B, con `make`** (Linux, macOS o Git Bash con make y uv):

```bash
cd services/incidents
make setup   # dependencias + .env
make run     # migra y arranca en :8004 con SQLite
make seed    # 4 incidentes de ejemplo
make test    # pruebas con cobertura
make lint    # ruff
make openapi # regenera contracts/incidents/openapi.yaml
```

**Opción C, Windows sin `make`** (PowerShell, requiere Python **3.12**):

```powershell
cd services\incidents
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
copy .env.example .env      # y pon DEBUG=true
.venv\Scripts\python manage.py migrate
.venv\Scripts\python manage.py loaddata incidentes_ejemplo
.venv\Scripts\python manage.py runserver 8004
.venv\Scripts\python -m pytest
```

**Opción D, solo pruebas en contenedor** (sin instalar Python):

```bash
docker run --rm -e DEBUG=true -v "$PWD:/app" -w /app python:3.12-slim \
  sh -c "pip install -q -r requirements-dev.txt && pytest && ruff check . && ruff format --check ."
```

**Opción E: PostgreSQL con Podman directamente (sin Compose)**

Esta alternativa permite ejecutar la base de datos de Incidents de manera independiente, sin depender del archivo Compose de la plataforma.

Requisitos: Podman instalado y en ejecución.

Desde la carpeta `services/incidents`:

1. Crear el archivo de configuración:

```bash
cp .env.example .env
```

2. Crear el volumen persistente y la red:

```bash
podman volume create incidents_postgres_data
podman network create incidents-net
```

Si ya existen, Podman conservará los recursos existentes.

3. Crear e iniciar PostgreSQL:

```bash
podman run -d --name incidents-db \
  --restart unless-stopped \
  --network incidents-net \
  --network-alias incidents-db \
  -e POSTGRES_DB=incidents_db \
  -e POSTGRES_USER=incidents_user \
  -e POSTGRES_PASSWORD=incidents_dev_2026 \
  -p 5444:5432 \
  -v incidents_postgres_data:/var/lib/postgresql/data \
  docker.io/library/postgres:16-alpine
```

4. Comprobar que PostgreSQL acepta conexiones:

```bash
podman exec incidents-db pg_isready -U incidents_user -d incidents_db
```

5. Configurar la conexión de Django dentro del contenedor:

```text
postgresql://incidents_user:incidents_dev_2026@incidents-db:5432/incidents_db
```

6. Aplicar las migraciones:

```bash
podman exec -e DATABASE_URL="postgresql://incidents_user:incidents_dev_2026@incidents-db:5432/incidents_db" incidents python manage.py migrate
```

**Administración de PostgreSQL:**

```bash
podman ps -a
podman logs incidents-db
podman stop incidents-db
podman start incidents-db
```

Los datos se conservan en el volumen `incidents_postgres_data`, incluso cuando se elimina y vuelve a crear el contenedor, siempre que no se elimine el volumen.

Para conectarse desde la computadora anfitriona se utiliza el puerto `localhost:5444`. Desde otros contenedores conectados a `incidents-net` se utiliza `incidents-db:5432`.

Las credenciales anteriores son exclusivamente para desarrollo local. No deben utilizarse en producción.

### CI/CD y despliegue

**CI** ([`Jenkinsfile`](Jenkinsfile)): se ejecuta con cambios en `services/incidents/**` y corre `platform/templates/ci/checks.py incidents lint|test`; en `develop` y en etiquetas construye y publica `ghcr.io/help-chair/hc-incidents` con `publish.py`.

**Helm** ([`platform/deploy/helm/stack/services/incidents.yaml`](../../platform/deploy/helm/stack/services/incidents.yaml)): API con sondas, `requests`/`limits`, migraciones en initContainer, JWKS de Accesos y tres workers:

| Worker | Comando | Qué hace |
|---|---|---|
| `incidents-sla` | `check_sla --loop 60` | Alertas de vencimiento y escalamiento automático |
| `incidents-outbox` | `publish_incident_observed --loop 5` | `incident.observed` hacia Problemas |
| `incidents-consumer` | `consume_events` | `event.routed` (R6/R9) desde Eventos |

**Smoke** después de desplegar: `make smoke` (o `python scripts/smoke.py`). Con `INCIDENTS_URL` y un `SMOKE_TOKEN` de agente recorre registrar → asignar → escalar → resolver → historial → cerrar.

**Imagen a mano:**

```bash
cd services/incidents
make build TAG=local
podman run -d --name incidents -p 8004:8004 \
  -e DATABASE_URL="postgresql://..." -e SECRET_KEY="..." \
  -e JWT_JWKS_URL="http://access:8002/api/access/v1/.well-known/jwks.json" \
  ghcr.io/help-chair/hc-incidents:local
```

### Contrato mínimo de servicio

- [x] `Dockerfile` y usuario no root
- [x] `GET /health/live` y `GET /health/ready`
- [x] Configuración solo por variables de entorno ([`.env.example`](.env.example))
- [x] Logs en JSON
- [x] API documentada con OpenAPI en `contracts/incidents/` (v1.0.0)
- [x] Eventos según `contracts/messages/` (`event.routed` de entrada, `incident.observed` de salida)
- [x] Imagen publicada en `ghcr.io/help-chair/hc-incidents` (Jenkins)
- [x] `requests`/`limits` de recursos declarados (Helm)
- [x] Cierre ordenado con `SIGTERM` (gunicorn como PID 1; los workers terminan la vuelta en curso)
- [x] `Jenkinsfile` propio, filtrado por `services/incidents/**`
- [x] JWT de Accesos con permisos por operación y aislamiento por empresa

### Pruebas

`make test`: **159 pruebas, 92 % de cobertura** (JWT real con RSA, SLA, escalamiento, encuesta, correo, monitor de SLA, mensajería, contrato OpenAPI y copias de esquemas). `make lint`: ruff sin hallazgos. Notas de la versión: [`docs/RELEASE-v1.0.0.md`](docs/RELEASE-v1.0.0.md).

### Fuera de alcance de v1.0.0 (backlog v1.1)

- **Categorías** de incidentes (#27).
- SLA con horario laboral y festivos (hoy 24×7, o el que calcule Eventos).
- Notificaciones dentro de la aplicación (campana); hoy son por correo y quedan en la bitácora.

---

## English

### Responsibility

**Does:** records incidents (something stopped working or works poorly), computes their priority with the impact × urgency matrix and their resolution SLA, assigns them, escalates them (manually or when the SLA is breached) and tracks their lifecycle until closure with a satisfaction survey.
**Does not:** root-cause analysis (Problems), standard requests (Requests), or store users, services or SLA policies (Access and Events). Other services' data is stored **only as text IDs**.

### Quick start

```bash
docker compose -f platform/deploy/local/compose.yaml up -d --build incidents incidents-db
curl localhost:8004/health/ready
```

API v1 under `/api/incidents/v1/` (Access JWT required): incidents CRUD without delete, `history/`, `escalate/`, `survey/` and `escalations/`. Workers: `check_sla`, `publish_incident_observed`, `consume_events`. Contract: [`contracts/incidents/openapi.yaml`](../../contracts/incidents/openapi.yaml). The Spanish section above has the model, priority matrix, states, SLA rules, permissions and every way of running the service.

### Monorepo rules

Work **only inside this folder**. If you must change another one, open a separate PR or coordinate with its owners. Guide: [`CONTRIBUTING.en.md`](../../CONTRIBUTING.en.md).
