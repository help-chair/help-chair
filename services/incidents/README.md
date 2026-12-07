# services/incidents

[English below ↓](#english)

> Gestión de Incidencias: fallas y degradaciones de servicio. / Incident Management: service failures and degradations.

|                                         |                                                                                             |
| --------------------------------------- | ------------------------------------------------------------------------------------------- |
| **Equipo / Team**                       | Equipo 4: Gestión de Incidencias / Incident Management (@decko67, @DiegoMH890)              |
| **Práctica ITIL v4 / ITIL v4 practice** | Incident Management                                                                         |
| **Imagen / Image**                      | `ghcr.io/help-chair/hc-incidents`                                                           |
| **Contrato / Contract**                 | [`contracts/incidents/openapi.yaml`](../../contracts/incidents/openapi.yaml) (v1.0.0, Fase 2 congelado) |
| **Puerto / Port**                       | 8004 (BD del compose: 5444)                                                                 |

## Español

### Responsabilidad

**Hace:** registra los incidentes (algo dejó de funcionar o funciona mal), calcula su prioridad con la matriz impacto × urgencia, los asigna a un agente y lleva su ciclo de vida hasta el cierre. El objetivo ITIL es **restablecer el servicio lo antes posible**.

**No hace:**

- Investigar la causa raíz → **Problemas** (consume nuestros incidentes por ID).
- Atender solicitudes donde nada está roto (p. ej. «necesito una laptop») → **Peticiones**.
- Guardar usuarios, servicios ni el SLA → **Accesos** y **Eventos**. Aquí solo se guardan sus **IDs como texto**, nunca una llave foránea entre bases de datos.
- Clasificar eventos → **Eventos** decide qué se convierte en incidente (regla 6).

### Stack tecnológico

- Python 3.12, Django 5 + Django REST Framework, drf-spectacular (OpenAPI).
- PostgreSQL 16 propia del servicio (`incidents-db`). Sin `DATABASE_URL` se usa SQLite, útil para pruebas.

### Modelo

`Incident` ([`incidents/models.py`](incidents/models.py)):

| Campo                                                  | Qué es                                                     |
| ------------------------------------------------------ | ---------------------------------------------------------- |
| `id`, `code`                                           | ID numérico y código legible (`INC-000042`)                |
| `title`, `description`                                 | Qué está fallando                                          |
| `impact`, `urgency`                                    | `alto`/`medio`/`bajo` y `alta`/`media`/`baja`              |
| `priority`                                             | `P1`–`P4`. **Se calcula sola**: no se puede asignar a mano |
| `status`                                               | Estado ITIL (ver abajo). Siempre nace en `nuevo`           |
| `reported_by`, `assigned_to`, `assignment_group`       | IDs de **Accesos**                                         |
| `affected_service`, `source_event_id`                  | IDs de **Eventos**                                         |
| `problem_id`                                           | ID de **Problemas**                                        |
| `sla_due_at`                                           | Fecha objetivo de resolución (se calculará en la Fase 2)   |
| `created_at`, `updated_at`, `resolved_at`, `closed_at` | Fechas; las de resolución y cierre se llenan solas         |

### Matriz de prioridad (impacto × urgencia)

| Impacto \ Urgencia | Alta       | Media    | Baja     |
| ------------------ | ---------- | -------- | -------- |
| **Alto**           | P1 Crítica | P2 Alta  | P3 Media |
| **Medio**          | P2 Alta    | P3 Media | P4 Baja  |
| **Bajo**           | P3 Media   | P4 Baja  | P4 Baja  |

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
- `rechazado`: no era un incidente (p. ej. era una petición). `cancelado`: ya no hace falta atenderlo.
- Tabla exacta: `TRANSITIONS` en [`incidents/models.py`](incidents/models.py). Una transición no permitida responde **400**.

### API (v1)

| Método  | Ruta                                | Qué hace                                                                                       |
| ------- | ----------------------------------- | ---------------------------------------------------------------------------------------------- |
| `GET`   | `/api/incidents/v1/incidents/`      | Lista paginada (50 por página), P1 primero. Filtros: `?status=`, `?priority=`, `?assigned_to=` |
| `POST`  | `/api/incidents/v1/incidents/`      | Registra un incidente (`title`, `impact`, `urgency`, `reported_by` obligatorios)               |
| `GET`   | `/api/incidents/v1/incidents/{id}/` | Detalle                                                                                        |
| `PATCH` | `/api/incidents/v1/incidents/{id}/` | Asignar, cambiar impacto o urgencia, o cambiar de estado                                       |
| `GET`   | `/api/incidents/v1/incidents/{id}/history/` | Bitácora de cambios: quién, qué campo, valor antes y valor nuevo                            |

No hay `PUT` ni `DELETE`: un incidente no se borra, se cancela. Documentación interactiva en `http://localhost:8004/api/docs/`.

```bash
curl -X POST localhost:8004/api/incidents/v1/incidents/ -H "Content-Type: application/json" \
  -d '{"title":"No abre nómina","impact":"medio","urgency":"alta","reported_by":"usr-ana"}'
```

### Historial de cambios

Cada modificación de un incidente (estado, prioridad, asignación, urgencia, etc.) queda registrada en una bitácora consultable a través del endpoint:

```
GET /api/incidents/v1/incidents/{id}/history/
```

La respuesta es una lista ordenada cronológicamente (más reciente primero) con los siguientes campos por entrada:

| Campo | Descripción |
|---|---|
| `id` | Identificador de la entrada de historial |
| `incident` | ID del incidente al que pertenece |
| `changed_by` | ID del usuario (Accesos) que hizo el cambio |
| `field_name` | Nombre del campo modificado |
| `old_value` | Valor anterior del campo |
| `new_value` | Valor nuevo del campo |
| `changed_at` | Fecha y hora del cambio |

Para registrar quién hizo el cambio, incluye el campo `changed_by` en el cuerpo de la petición `PATCH`:

```bash
curl -X PATCH localhost:8004/api/incidents/v1/incidents/1/ -H "Content-Type: application/json" \
  -d '{"status":"asignado","assigned_to":"usr-marta","changed_by":"usr-marta"}'
```

Si no se envía `changed_by`, se registra como `"sistema"`.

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

El microservicio Incidents cuenta con su propio pipeline de Jenkins en [`services/incidents/Jenkinsfile`](Jenkinsfile), basado en la plantilla común [`platform/templates/Jenkinsfile.template`](../../platform/templates/Jenkinsfile.template) y siguiendo el mismo patrón que `services/access` y `services/events`.

El pipeline se ejecuta cuando hay cambios en `services/incidents/**` (o forzado con el parámetro `FORCE_CI`) y consta de las siguientes etapas:

1. **Checkout**: obtiene el código del repositorio.
2. **Lint**: ejecuta `make lint` (ruff check + ruff format --check).
3. **Test**: ejecuta `make test` (pytest con cobertura).
4. **Build**: construye la imagen OCI con `make build TAG="$GIT_COMMIT"`, etiquetada como `ghcr.io/help-chair/hc-incidents:<commit>`.
5. **Publish** (opcional): si se configuran `GHCR_USERNAME` y `GHCR_TOKEN` en Jenkins, ejecuta `make publish` para subir la imagen a GHCR con las etiquetas `<commit>` y `latest`.

#### Variables de entorno requeridas en Jenkins

| Variable | Descripción | Obligatoria |
|---|---|---|
| `GHCR_USERNAME` | Usuario de GitHub Container Registry | Solo para Publish |
| `GHCR_TOKEN` | Token de acceso personal (PAT) de GitHub con `write:packages` | Solo para Publish |
| `CI_CONTAINER` | Motor de contenedores (default: `podman`) | No |
| `CI_DATABASE_URL` | URL de BD para pruebas (default: SQLite in-memory) | No |

#### Descargar y ejecutar la imagen publicada

Una vez publicada en GHCR, la imagen se puede descargar y ejecutar:

```bash
# Descargar la imagen
podman pull ghcr.io/help-chair/hc-incidents:<TAG>

# Ejecutar con PostgreSQL (variables de entorno requeridas)
podman run -d --name incidents \
  --network incidents-net \
  -e DATABASE_URL="postgresql://incidents_user:incidents_dev_2026@incidents-db:5432/incidents_db" \
  -e SECRET_KEY="..." \
  -e DEBUG=false \
  -p 8004:8004 \
  ghcr.io/help-chair/hc-incidents:<TAG>
```

#### Construir localmente

```bash
cd services/incidents
make build TAG=local
podman run -d --name incidents -p 8004:8004 \
  -e DATABASE_URL="postgresql://..." \
  -e SECRET_KEY="..." \
  localhost/incidents:local
```

### Contrato mínimo de servicio

- [x] `Dockerfile` y usuario no root
- [x] `GET /health/live` y `GET /health/ready`
- [x] Configuración solo por variables de entorno (`.env.example`)
- [x] Logs en JSON
- [x] API documentada con OpenAPI en `contracts/incidents/` (v1.0.0, Fase 2 congelado)
- [ ] Eventos según `contracts/messages/` (el sobre común aún no existe; Fase 2)
- [x] Imagen publicada en `ghcr.io/help-chair/hc-incidents` (Jenkins, Fase 2; requiere credenciales GHCR configuradas en Jenkins)
- [ ] `requests`/`limits` de recursos declarados (Helm, Fase 2–3)
- [x] Cierre ordenado con `SIGTERM` (gunicorn como PID 1)
- [x] `Jenkinsfile` propio, filtrado por `services/incidents/**` (Fase 2)
- [x] Historial de cambios (`GET /api/incidents/v1/incidents/{id}/history/`)

### Pendiente para la Fase 2

- **Autenticación:** validar el JWT de Accesos. Hoy la API v1 **no tiene autenticación**: no exponerla fuera del entorno local.
- **SLA:** calcular `sla_due_at` con el SLA por prioridad de Eventos (D-11) y pausarlo en `en_espera`.
- **Mensajería:** consumidor de eventos (`manage.py consume_events`) y publicación de `incident.*` para Problemas, según `contracts/messages/`. (No implementado: depende del contrato común `contracts/messages/` que aún no existe).
- **Categorías** de incidentes (#27).

---

## English

### Responsibility

**Does:** records incidents (something stopped working or works poorly), computes their priority with the impact × urgency matrix, assigns them to an agent and tracks their lifecycle until closure.
**Does not:** root-cause analysis (Problems), standard requests (Requests), or store users, services or SLAs (Access and Events). Other services' data is stored **only as text IDs**.

### Quick start

```bash
docker compose -f platform/deploy/local/compose.yaml up -d --build incidents incidents-db
curl localhost:8004/health/ready
```

API: `GET/POST /api/incidents/v1/incidents/`, `GET/PATCH /api/incidents/v1/incidents/{id}/`. Contract: [`contracts/incidents/openapi.yaml`](../../contracts/incidents/openapi.yaml). The Spanish section above has the model, priority matrix, states and every way of running the service.

### Monorepo rules

Work **only inside this folder**. If you must change another one, open a separate PR or coordinate with its owners. Guide: [`CONTRIBUTING.en.md`](../../CONTRIBUTING.en.md).
