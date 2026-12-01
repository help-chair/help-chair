# Módulo de Gestión de Eventos y Monitoreo (Frontend)

Documentación técnica y funcional de la vista de **Gestión de Eventos** en el Service Desk de Help Chair (Equipo 1 · ITIL v4 *Monitoring & Event Management*).

---

## 1. Descripción Funcional de la Vista

La pantalla [`EventsPage`](../../src/features/events/EventsPage.tsx) funciona como consola de monitoreo de eventos operacionales del stack. Al entrar a la sección **Gestión de Eventos** desde la barra lateral:

1. **Carga paginada desde el backend (`limit=20`):** solicita los eventos ordenados por última detección (`ordering=-last_seen_at`, `limit`, `offset`) y navega entre páginas con los controles **Anterior** y **Siguiente**.
2. **Manejo de errores sin datos ficticios:** el módulo no usa datos mock de respaldo; si `services/events` no está disponible o el ingress devuelve una respuesta inválida, muestra una alerta con el mensaje del error y el botón **Reintentar**.
3. **Filtros y búsqueda contra el backend (`GET /api/events/v1/events`):**
   - **Tarjetas por severidad (`event_type`):** *Todos los Eventos*, *Informativos* (`INFORMATION`), *Advertencias* (`WARNING`) y *Excepciones* (`EXCEPTION`).
   - **Selectores:** filtro por **Estado** (`state`) y por **Categoría** (`category`).
   - **Buscador (`search`):** consulta al backend por título o mensaje con *debounce* de 250 ms.
4. **Tabla de eventos:**
   - Muestra el rango `Mostrando X–Y de Z eventos` y el indicador `Página N de M`.
   - En cada fila presenta **ID / Hora** (`last_seen_at` y contador de ocurrencias `· ×N`), **Tipo ITIL**, **Descripción del Evento** (`title`, `category` y `priority`), **Origen / Servicio** (`origin` y `service_code`), **Destino**, **Estado** y el botón **Ver**.
5. **Modal de detalle (`GET /api/events/v1/events/{id}`):**
   - [`EventDetailModal`](../../src/features/events/EventDetailModal.tsx) consulta el detalle completo (`EventDetail`) y muestra mensaje completo, servicio de negocio (`service`), impacto/urgencia, asignación, tiempos de SLA, código de cierre, *fingerprint*, tabla de enrutamiento (`routing[]`) y `payload` JSON.

### Capturas de pantalla (vista local)

**Vista principal con listado paginado y filtros:**

![Vista principal de Gestión de Eventos](./events.png)

**Filtro activo por tipo `EXCEPTION`:**

![Filtro de excepciones en Gestión de Eventos](./events-filtro-excepciones.png)

**Modal de detalle completo (`GET /events/{id}`):**

![Modal de detalle de evento](./events-detalle.png)

**Estado de error cuando el servicio no responde:**

![Estado de error con botón Reintentar](./events-error.png)

---

## 2. Arquitectura y Archivos Relacionados

| Archivo | Responsabilidad |
| --- | --- |
| [`frontend/src/features/events/EventsPage.tsx`](../../src/features/events/EventsPage.tsx) | Componente principal de la vista: tarjetas de severidad, búsqueda, selectores de estado/categoría, paginación y tabla. |
| [`frontend/src/features/events/EventDetailModal.tsx`](../../src/features/events/EventDetailModal.tsx) | Modal accesible (`role="dialog"`) que carga y presenta el detalle completo de un evento (`EventDetail`). |
| [`frontend/src/features/events/api.ts`](../../src/features/events/api.ts) | Adaptadores de la feature (`cargarPaginaEventos`, `cargarEventos`, `cargarDetalleEvento`) con validación de esquema. |
| [`frontend/src/features/events/data.ts`](../../src/features/events/data.ts) | Catálogos de presentación (`TIPO_BADGE`, `TIPO_LABEL`, `CATEGORIA_LABEL`, `DESTINO_LABEL`, `ESTADO_LABEL`, `IMPACTO_URGENCIA_LABEL`, `CIERRE_LABEL`, `IMPORTANCIA_SERVICIO_LABEL`) y formateadores (`hora`, `fechaHora`). |
| [`frontend/src/features/events/types.ts`](../../src/features/events/types.ts) | Re-exporta los tipos del contrato definidos en `src/api/events.ts`. |
| [`frontend/src/api/events.ts`](../../src/api/events.ts) | Cliente HTTP tipado según `contracts/events/openapi.yaml` v1.1 (`listarEventos`, `obtenerEvento`, `actualizarEvento`, `listarNotificaciones`, `marcarNotificacionLeida`). |
| [`frontend/src/api/events.test.ts`](../../src/api/events.test.ts) | Pruebas unitarias (Vitest) del cliente HTTP de Eventos. |
| [`frontend/src/features/events/EventsPage.test.tsx`](../../src/features/events/EventsPage.test.tsx) | Pruebas de componente para paginación, filtros al backend, modal de detalle y estado de error. |
| [`frontend/src/features/access/navegacion.ts`](../../src/features/access/navegacion.ts) | Control de acceso en navegación: la pestaña `events` requiere el permiso `tickets:atender`. |
| [`frontend/src/App.tsx`](../../src/App.tsx) | Renderiza `<EventsPage />` cuando `tabActual === 'events'`. |

---

## 3. Conexión con el Backend (`services/events`)

- **Contrato OpenAPI:** [`contracts/events/openapi.yaml`](../../../contracts/events/openapi.yaml) (v1.1 — mergeado en PR #362)
- **Ruta base en el gateway:** `/api/events/v1` (el gateway resuelve la empresa/tenant a partir del encabezado `Host`).
- **Autenticación:** los endpoints de gestión y notificaciones exigen `Authorization: Bearer <JWT>` RS256 con el permiso funcional `tickets:atender` en el claim `permisos`. El cliente los añade automáticamente desde la sesión de Accesos (`cabeceraDeSesion`).

### Endpoints disponibles (v1.1)

```http
# Públicos (sin JWT)
GET  /api/events/v1/events?ordering=-last_seen_at&limit=20&offset=0
GET  /api/events/v1/events/{id}

# Autenticados (requieren JWT + tickets:atender)
PATCH /api/events/v1/events/{id}
GET   /api/events/v1/events/notifications
PATCH /api/events/v1/events/notifications/{id}
```

### Parámetros soportados por el cliente (`EventosFiltros`)

La función [`listarEventos`](../../src/api/events.ts) serializa como *query string* los filtros del contrato:

- `event_type`, `state`, `category`, `priority`, `origin`
- `service_code`, `assigned_to_ref`, `open`
- `search`, `ordering`, `limit`, `offset`

### Estado de integración

| Endpoint | Función cliente | Integrado en UI |
|---|---|---|
| `GET /events` | `listarEventos()` | ✅ `EventsPage` — paginación + filtros |
| `GET /events/{id}` | `obtenerEvento()` | ✅ `EventDetailModal` |
| `PATCH /events/{id}` | `actualizarEvento()` | 🔧 Disponible en API; pendiente de exponer en UI (formulario de asignación/clasificación) |
| `GET /events/notifications` | `listarNotificaciones()` | 🔧 Disponible en API; pendiente de exponer en UI (campana de notificaciones) |
| `PATCH /events/notifications/{id}` | `marcarNotificacionLeida()` | 🔧 Disponible en API; pendiente de exponer en UI |

> **Pendiente:** acciones de ciclo de vida (`POST /events/{id}/transitions`), historial de cambios (`GET /events/{id}/history`) y catálogos de configuración — cubiertos por issue `#336`.

---

## 4. Cómo Probar Localmente

Desde la carpeta `frontend/`:

```bash
# Ejecutar pruebas unitarias del módulo de Eventos
npm run test -- src/api/events.test.ts src/features/events/EventsPage.test.tsx

# Levantar el servidor de desarrollo Vite
npm run dev
```

Para ver datos reales en `http://localhost:5173`, el servicio `services/events` (y `services/access` para iniciar sesión con un rol que tenga permiso `tickets:atender`) deben estar accesibles detrás del proxy/gateway configurado en `/api`.

---

## 5. Accesibilidad (WCAG 2.1 AA)

Consulta el reporte de auditoría y las correcciones aplicadas en [accessibility.md](./accessibility.md).
