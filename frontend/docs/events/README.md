# Módulo de Gestión de Eventos y Monitoreo (Frontend)

Documentación técnica, funcional y evidencias de despliegue local con Docker de la vista de **Gestión de Eventos** y **Configuración Operativa** en el Service Desk de Help Chair (Equipo 1 · ITIL v4 *Monitoring & Event Management*).

---

## 1. Descripción Funcional de las Vistas

### 1.1 Consola de Gestión de Eventos (`EventsPage`)

La pantalla [`EventsPage`](../../src/features/events/EventsPage.tsx) funciona como consola de monitoreo y gestión de eventos operacionales del stack. Al entrar a la sección **Gestión de Eventos** desde la barra lateral:

1. **Carga paginada desde el backend (`limit=20`):** solicita los eventos ordenados por última detección (`ordering=-last_seen_at`, `limit`, `offset`) y navega entre páginas con los controles **Anterior** y **Siguiente**.
2. **Manejo de errores sin datos ficticios:** el módulo no usa datos mock de respaldo; si `services/events` no está disponible o el ingress devuelve una respuesta inválida, muestra una alerta con el mensaje del error y el botón **Reintentar**.
3. **Filtros y búsqueda contra el backend (`GET /api/events/v1/events`):**
   - **Tarjetas por severidad (`event_type`):** *Todos los Eventos*, *Informativos* (`INFORMATION`), *Advertencias* (`WARNING`) y *Excepciones* (`EXCEPTION`).
   - **Selectores:** filtro por **Estado** (`state`) y por **Categoría** (`category`).
   - **Buscador (`search`, máximo 100 caracteres):** consulta al backend por título o mensaje con *debounce* de 250 ms.
4. **Modal de detalle, triage, transiciones, historial y KB (`EventDetailModal`):**
   - [`EventDetailModal`](../../src/features/events/EventDetailModal.tsx) consulta `GET /events/{id}` y `GET /events/{id}/history`.
   - Para usuarios con permiso `tickets:atender`, habilita **Gestión y Triage** (`PATCH /events/{id}`: categoría, impacto, urgencia, responsable, grupo y nota interna) y **Cambio de Estado** (`GET/POST /events/{id}/transitions`, incluyendo código de cierre cuando pasa a `CLOSED`).
   - Si el evento recibió auto-respuesta de la Base de Conocimiento (Regla 2, `kb_response`), muestra el artículo sugerido y permite a quien reportó el evento responder la encuesta (`POST /events/{id}/kb-survey`).
5. **Notificaciones in-app (`EventNotificationsBell`):**
   - La campana del header (`ServiceDeskLayout`) consume `GET /events/notifications` y `PATCH /events/notifications/{id}` mostrando el contador de no leídas, vencimientos SLA y acceso rápido a la consola.

### 1.2 Configuración Operativa (`EventsConfigPage`)

La pantalla [`EventsConfigPage`](../../src/features/events/EventsConfigPage.tsx) (pestaña **Configuración**, permiso `empresa:configurar`) administra:

- **Catálogo de Servicios de Negocio:** alta, edición y eliminación (`GET/POST /services`, `PATCH/DELETE /services/{id}`).
- **Matriz de Prioridad (Impacto × Urgencia):** las 9 celdas (`GET /priority-matrix`, `PUT /priority-matrix/{impact}/{urgency}`) con guardado inmediato.

---

## 2. Capturas de Pantalla (Validación Local con Docker + `seed_demo`)

Evidencias obtenidas contra contenedores locales reales de `services/events` (sembrado con `python manage.py seed_demo`), `services/access` (JWT RS256) y `frontend` levantado con [`docker-compose.dev.yml`](../../docker-compose.dev.yml):

**Consola de Gestión de Eventos con datos reales de `seed_demo` (8 eventos R1–R9):**

![Consola de Eventos con datos reales en Docker](./events-docker-lista.png)

**Modal de detalle con SLA, servicio de negocio y panel de Gestión y Triage:**

![Modal de detalle y triage en Docker](./events-docker-detalle.png)

**Notificaciones in-app en el header (con el evento `eb41a26a` recién transicionado a `Asignado` tras el triage):**

![Notificaciones in-app de Eventos en Docker](./events-docker-notificaciones.png)

**Configuración Operativa: Catálogo de Servicios (`demo-collaboration`, `demo-platform-core`) y Matriz de Prioridad 3×3:**

![Configuración de Servicios y Matriz de Prioridad en Docker](./events-docker-config.png)

### Capturas anteriores de referencia (estados de filtro y error)

**Filtro activo por tipo `EXCEPTION`:**

![Filtro de excepciones en Gestión de Eventos](./events-filtro-excepciones.png)

**Estado de error cuando el servicio no responde:**

![Estado de error con botón Reintentar](./events-error.png)

---

## 3. Arquitectura y Archivos Relacionados

| Archivo | Responsabilidad |
| --- | --- |
| [`frontend/src/features/events/EventsPage.tsx`](../../src/features/events/EventsPage.tsx) | Consola principal: tarjetas de severidad, búsqueda, filtros de estado/categoría, paginación y tabla/tarjetas responsivas. |
| [`frontend/src/features/events/EventDetailModal.tsx`](../../src/features/events/EventDetailModal.tsx) | Modal accesible (`role="dialog"`) con detalle, triage (`PATCH`), transiciones (`POST`), historial, enrutamiento, payload y encuesta KB (R2). |
| [`frontend/src/features/events/EventNotificationsBell.tsx`](../../src/features/events/EventNotificationsBell.tsx) | Campana de notificaciones in-app en el header del Service Desk. |
| [`frontend/src/features/events/EventsConfigPage.tsx`](../../src/features/events/EventsConfigPage.tsx) | Administración del catálogo de servicios de negocio y matriz de prioridad 3×3. |
| [`frontend/src/api/events.ts`](../../src/api/events.ts) | Cliente HTTP tipado según `contracts/events/openapi.yaml` v1.1. |
| [`frontend/src/api/events.test.ts`](../../src/api/events.test.ts) | Pruebas unitarias (Vitest) del cliente HTTP de Eventos. |
| [`frontend/src/features/events/EventsPage.test.tsx`](../../src/features/events/EventsPage.test.tsx) | Pruebas de componente de consola, detalle, triage, transiciones, historial y encuesta KB. |
| [`frontend/src/features/events/EventNotificationsBell.test.tsx`](../../src/features/events/EventNotificationsBell.test.tsx) | Pruebas de componente de notificaciones in-app. |
| [`frontend/src/features/events/EventsConfigPage.test.tsx`](../../src/features/events/EventsConfigPage.test.tsx) | Pruebas de componente del catálogo de servicios y matriz de prioridad. |

---

## 4. Conexión con el Backend (`services/events`)

- **Contrato OpenAPI:** [`contracts/events/openapi.yaml`](../../../contracts/events/openapi.yaml) (v1.1)
- **Ruta base en el gateway:** `/api/events/v1` (el gateway/ingress resuelve la empresa a partir del encabezado `Host`).
- **Autenticación:** `Authorization: Bearer <JWT>` RS256 emitido por `services/access`. El cliente lo añade automáticamente desde la sesión en memoria.

### Estado de integración

| Endpoint | Función cliente | Integrado en UI |
| --- | --- | --- |
| `GET /events` | `listarEventos()` | ✅ `EventsPage` — paginación + filtros |
| `GET /events/{id}` | `obtenerEvento()` | ✅ `EventDetailModal` |
| `PATCH /events/{id}` | `actualizarEvento()` | ✅ `EventDetailModal` — formulario de triage (`tickets:atender`) |
| `GET /events/{id}/transitions` | `obtenerTransicionesPermitidas()` | ✅ `EventDetailModal` |
| `POST /events/{id}/transitions` | `transicionarEvento()` | ✅ `EventDetailModal` — cambio de estado (`tickets:atender`) |
| `GET /events/{id}/history` | `listarHistorialEvento()` | ✅ `EventDetailModal` — historial de cambios |
| `POST /events/{id}/kb-survey` | `responderEncuestaKb()` | ✅ `EventDetailModal` — encuesta de auto-respuesta KB (R2) |
| `GET /events/notifications` | `listarNotificaciones()` | ✅ `EventNotificationsBell` |
| `PATCH /events/notifications/{id}` | `marcarNotificacionLeida()` | ✅ `EventNotificationsBell` |
| `GET/POST /services`, `PATCH/DELETE /services/{id}` | `listarServicios()`, `crearServicio()`, `actualizarServicio()`, `eliminarServicio()` | ✅ `EventsConfigPage` (`empresa:configurar`) |
| `GET /priority-matrix`, `PUT /priority-matrix/{impact}/{urgency}` | `obtenerMatrizPrioridad()`, `actualizarCeldaMatriz()` | ✅ `EventsConfigPage` (`empresa:configurar`) |

---

## 5. Cómo Probar Localmente con Docker

### 5.1 Smoke test de la imagen de producción (`frontend/Dockerfile`)

El contenedor Nginx de producción sirve únicamente los archivos estáticos de la SPA, `/config.json` y los health checks; **no hace proxy de `/api/*`** (en producción lo enruta el Ingress/Gateway de Plataforma). Para validar el contenedor solo:

```bash
docker build -t hc-frontend:local-test frontend
docker run -d --rm --name hc-frontend-smoke -p 127.0.0.1:8080:8080 -e BASE_DOMAIN=help-chair.com hc-frontend:local-test

curl http://127.0.0.1:8080/health/live   # {"status":"ok"}
curl http://127.0.0.1:8080/health/ready  # {"status":"ok"}
curl http://127.0.0.1:8080/config.json   # {"BASE_DOMAIN":"help-chair.com"}

docker stop hc-frontend-smoke
```

### 5.2 Prueba completa de Eventos con datos reales (`docker-compose.dev.yml` + `seed_demo`)

Para probar el frontend conectado a `services/events` y `services/access` reales en local:

```bash
# 1. Levantar los microservicios backend y sus bases de datos
docker compose -f platform/deploy/local/compose.yaml up -d --build events events-db access access-db

# 2. Sembrar datos de demostración de Eventos (reglas R1–R9, servicios y matriz)
docker exec help-chair-events-1 python manage.py seed_demo

# 3. Levantar el frontend en Docker con el proxy de Vite hacia 8001 (events) y 8002 (access)
docker compose -f frontend/docker-compose.dev.yml up -d
```

Abre `http://localhost:5173/?site=desk` e inicia sesión con un usuario de `services/access` que tenga `tickets:atender` (y `empresa:configurar` para ver la pestaña **Configuración**).

> **Nota conocida al construir `services/events`:** tras el endurecimiento de `ALLOWED_HOSTS` (#337), si `services/events/Dockerfile` falla en `collectstatic` con `ImproperlyConfigured`, es necesario pasar `ALLOWED_HOSTS=localhost` en ese paso de build (pendiente de corrección en Equipo 1).

### 5.3 Pruebas unitarias locales

```bash
cd frontend
npm run test -- --run src/api/events.test.ts src/features/events/EventsPage.test.tsx src/features/events/EventNotificationsBell.test.tsx src/features/events/EventsConfigPage.test.tsx
```

---

## 6. Accesibilidad (WCAG 2.1 AA)

Consulta el reporte de auditoría y las correcciones aplicadas en [accessibility.md](./accessibility.md).
