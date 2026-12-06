# Gestión de Incidencias (Equipo 4 · Incident Management)

Vista del Service Desk donde los agentes registran, clasifican, escalan y cierran incidentes. Todos los datos salen de **`services/incidents`** con el contrato [`contracts/incidents/openapi.yaml`](../../../contracts/incidents/openapi.yaml). No hay datos de ejemplo en la app.

- Se abre desde el menú lateral → **Incidencias** (necesita el permiso `tickets:atender`).
- Diseño en Figma: [`frontend/DESIGN.md`](../../DESIGN.md), página «02. Gestión de Incidencias».
- Accesibilidad WCAG 2.1 AA (auditoría con axe-core, teclado y lector de pantalla): [`accessibility.md`](accessibility.md).
- Diseño responsivo en móvil, tablet y escritorio: [sección 3](#3-diseño-responsivo).

## 1. Capturas

Tomadas de la app real a 1440 px el 30-nov-2026, con datos de prueba que tienen la forma del contrato.

| Captura | Qué muestra |
|---|---|
| [`gestion-incidencias.png`](gestion-incidencias.png) | Vista principal: indicadores, tabla con el estado ITIL, el agente asignado, el servicio afectado y el SLA, y los avisos de escalamiento |
| [`modal-nuevo-ticket.png`](modal-nuevo-ticket.png) | Modal «Abrir ticket» con la prioridad calculada (impacto alto × urgencia alta = P1 · Crítica) |
| [`incidente-registrado-y-escalado.png`](incidente-registrado-y-escalado.png) | Incidente recién registrado (resaltado arriba) y escalado a Nivel 2, con su aviso |
| [`incidencias-sin-registros.png`](incidencias-sin-registros.png) | Estado vacío: invita a registrar el primer incidente |
| [`incidencias-error-conexion.png`](incidencias-error-conexion.png) | Error de conexión con el servicio y botón **Reintentar** |
| [`incidencias-movil-375.png`](incidencias-movil-375.png), [`incidencias-tablet-768.png`](incidencias-tablet-768.png), [`incidencias-escritorio-1280.png`](incidencias-escritorio-1280.png) | La vista a 375, 768 y 1280 px (ver [sección 3](#3-diseño-responsivo)) |
| [`modal-nuevo-ticket-movil-375.png`](modal-nuevo-ticket-movil-375.png) | Modal «Abrir ticket» a 375 px |
| [`../dashboard/menu-movil-375.png`](../dashboard/menu-movil-375.png) | Menú lateral abierto con la hamburguesa a 375 px |
| [`figma-gestion-incidencias.png`](figma-gestion-incidencias.png), [`figma-modal-nuevo-ticket.png`](figma-modal-nuevo-ticket.png) | Diseño original en Figma (referencia) |

![Vista principal de Gestión de Incidencias](gestion-incidencias.png)

## 2. Qué hace cada parte de la vista

| Parte | Qué hace |
|---|---|
| **Indicadores** | Tickets abiertos (y cuántos llegaron en la última hora), cerrados hoy, críticos activos (P1) y escalados (y cuántos están en Nivel 3). Se calculan en el navegador con la lista del servicio. |
| **Tabla** | Un renglón por incidente: código (`INC-000042`), hora de registro, solicitante, canal, descripción y servicio afectado, urgencia, prioridad (P1–P4), impacto, estado ITIL, SLA, nivel y agente asignado. Se filtra por abiertos o cerrados y por prioridad. |
| **Acciones** | **Escalar** sube el caso un nivel (hasta el 3). **Cerrar** lo resuelve y lo cierra en el servicio. Mientras el servicio responde, los botones de ese renglón se desactivan. |
| **Escalamientos a Incidentes** | Un aviso por cada caso abierto en Nivel 2 o 3, para que Incidentes llame a un supervisor o al jefe de área. «Marcar como llamado» lo deja registrado. |
| **Abrir ticket** | Registra un incidente nuevo. Valida los campos obligatorios, lleva el foco al primer error y, si el servicio rechaza el alta, conserva lo capturado y muestra el motivo. |

## 3. Diseño responsivo

La vista se probó a **375 px** (móvil), **768 px** (tablet) y **1280 px** (escritorio). En ninguna hay scroll horizontal en la página. El punto de quiebre es `lg` (1024 px), el mismo del menú lateral.

| Parte | Menos de 1024 px (móvil y tablet) | 1024 px o más (escritorio) |
|---|---|---|
| **Menú lateral** (`ServiceDeskLayout`, común a todo el Service Desk) | Oculto. El botón **Abrir menú** (hamburguesa) del encabezado lo abre como panel sobre la página, con fondo oscuro. Se cierra con **Cerrar menú**, con `Escape`, al tocar el fondo o al elegir una sección. Mientras está abierto, el resto de la página queda inerte (`inert`) y el foco vuelve a la hamburguesa al cerrarlo. | Fijo a la izquierda, como siempre; la hamburguesa no se muestra. |
| **Encabezado** | Título recortado con «…» si no cabe. «Gateway del Stack» y el nombre del usuario se ocultan por debajo de 768 px; «Salir» queda solo con su ícono (conserva `aria-label="Salir"`). | Completo. |
| **Indicadores** | Una columna en móvil y dos en tablet. | Dos columnas entre 1024 y 1279 px; cuatro desde 1280 px. |
| **Lista de incidentes** | **Tarjetas** (`<ul aria-label="Incidentes">`): código, hora, canal, estado ITIL y SLA, descripción y servicio, urgencia / prioridad / impacto, solicitante, nivel, agente y los botones **Escalar** y **Cerrar**. Los filtros ocupan todo el ancho en móvil. | **Tabla**. Si no cabe, se desplaza en horizontal dentro de su tarjeta y las columnas **ID** y **Acción** quedan fijas a los lados, para que los botones siempre estén a la vista. |
| **Modal «Abrir ticket»** | Centrado, con un alto máximo del 90 % de la pantalla y scroll interno, así que nunca sale de ella. Debajo de 640 px los botones se apilan. | Igual, con los botones en una fila. |

Las tarjetas y la tabla usan los mismos componentes (`EstadoIncidente`, `LevelIndicator`, `Acciones`, …), así que las acciones y sus `aria-label` (`Escalar INC-000042`) son iguales en las dos. Solo se dibuja una de las dos: la decisión la toma `useMediaQuery(ESCRITORIO)` (`src/lib/useMediaQuery.ts`). En las pruebas con jsdom, que no tiene media queries, se usa la vista de escritorio.

| Móvil (375 px) | Tablet (768 px) |
|---|---|
| ![Incidencias en móvil, con tarjetas](incidencias-movil-375.png) | ![Incidencias en tablet, con tarjetas e indicadores en dos columnas](incidencias-tablet-768.png) |

![Incidencias a 1280 px: la tabla desplazada mantiene fijas las columnas ID y Acción](incidencias-escritorio-1280.png)

## 4. Archivos

| Archivo | Responsabilidad |
|---|---|
| [`src/api/incidents.ts`](../../src/api/incidents.ts) | Cliente HTTP y tipos del contrato (`Incident`, `IncidentStatus`, …): `listarIncidentes`, `crearIncidente`, `actualizarIncidente`. |
| [`src/features/incidents/IncidentsPage.tsx`](../../src/features/incidents/IncidentsPage.tsx) | Página del módulo: arma la vista, muestra avisos y los estados de carga, vacío y error. |
| [`src/features/incidents/useTickets.ts`](../../src/features/incidents/useTickets.ts) | Estado del módulo y acciones (cargar, crear, escalar, cerrar, marcar llamada). Cada acción espera la respuesta del servicio y devuelve éxito o el mensaje de error. |
| [`src/features/incidents/api.ts`](../../src/features/incidents/api.ts) | Traduce el contrato a la vista y viceversa: paginación, alta, escalamiento y cierre por transiciones. |
| [`src/features/incidents/types.ts`](../../src/features/incidents/types.ts) | Tipos de la vista (`Ticket`, `Escalation`, `NewTicketInput`). |
| [`src/features/incidents/data.ts`](../../src/features/incidents/data.ts) | Catálogos y cálculos: etiquetas de urgencia, impacto, prioridad y estado ITIL; matriz de prioridad; indicadores; formatos de fecha. |
| [`src/features/incidents/TicketTable.tsx`](../../src/features/incidents/TicketTable.tsx) | Filtros y lista de incidentes: tabla en escritorio y tarjetas en móvil y tablet, con estado ITIL, SLA, nivel y acciones. |
| [`src/features/incidents/MetricsRow.tsx`](../../src/features/incidents/MetricsRow.tsx) | Fila de indicadores. |
| [`src/features/incidents/EscalationPanel.tsx`](../../src/features/incidents/EscalationPanel.tsx) | Avisos de escalamiento. |
| [`src/features/incidents/NewTicketModal.tsx`](../../src/features/incidents/NewTicketModal.tsx), [`EvidenceDropzone.tsx`](../../src/features/incidents/EvidenceDropzone.tsx) | Modal «Abrir ticket» y carga de evidencia. |
| [`src/App.tsx`](../../src/App.tsx) | Monta la página y le pasa el ID del agente de la sesión (`agenteId`). |
| [`src/lib/useMediaQuery.ts`](../../src/lib/useMediaQuery.ts) | Hook `useMediaQuery` y la constante `ESCRITORIO` (`min-width: 1024px`): decide entre tabla y tarjetas, y si el menú lateral es fijo o un panel. |

## 5. Conexión con el backend (`services/incidents`)

Las llamadas usan rutas relativas. En desarrollo, el proxy de Vite las manda a `http://localhost:8004`; en testing y producción, el ingress las manda al servicio. El JWT de la sesión viaja solo en `Authorization: Bearer` (`src/api/client.ts`).

| Acción en la vista | Llamada | Detalle |
|---|---|---|
| Abrir la vista y «Reintentar» | `GET /api/incidents/v1/incidents/?page=N` | Recorre las páginas (50 por página) mientras haya `next`, con un tope de 20. El servicio las entrega ordenadas: P1 primero y luego del más reciente al más antiguo. |
| «Crear ticket» | `POST /api/incidents/v1/incidents/` | Envía `title` (los primeros 200 caracteres de la descripción), `description`, `impact`, `urgency`, `reported_by` (ID del solicitante), `assignment_group: "nivel-1"` y, si se capturó, `affected_service`. El servicio asigna el código, el estado `nuevo` y la prioridad. |
| «Escalar» | `PATCH /api/incidents/v1/incidents/{id}/` | `{ "assignment_group": "nivel-2" }` o `"nivel-3"`. El nivel de la vista se lee de ese grupo; cualquier otro grupo cuenta como Nivel 1. |
| «Cerrar» | `PATCH …/{id}/` (varias veces) | Sigue las transiciones del servicio (`services/incidents/incidents/models.py`) hasta `cerrado`: `nuevo → asignado → en_proceso → resuelto → cerrado`. Si no tenía agente, al pasar a `asignado` se asigna a quien lo cierra. Si un paso falla, la vista vuelve a leer la lista para mostrar el estado real. |

**Del contrato a la vista**

| Campo del contrato | En la vista |
|---|---|
| `code` | ID del renglón (`INC-000042`); `id` numérico se usa en las rutas `/{id}/`. |
| `status` | Insignia con el estado ITIL (Nuevo, Asignado, En proceso, En espera, Resuelto, Cerrado, Rechazado, Cancelado, Reabierto). `resuelto`, `cerrado`, `rechazado` y `cancelado` cuentan como cerrados en filtros e indicadores. |
| `priority` | `P1 · Crítica`, `P2 · Alta`, `P3 · Media`, `P4 · Baja`. **No se elige**: el servicio la calcula con la matriz impacto × urgencia (`services/incidents/incidents/priority.py`). El modal muestra una vista previa con la misma matriz (`prioridadCalculada` en `data.ts`). |
| `impact`, `urgency` | Insignias de color; en el modal, listas desplegables. |
| `assignment_group` | Nivel de escalamiento (`nivel-1`, `nivel-2`, `nivel-3`). |
| `assigned_to` | Agente asignado, bajo el nivel. |
| `affected_service` | «Servicio: …» bajo la descripción; campo opcional en el modal. |
| `sla_due_at` | «Vence 18:45» o, si ya pasó, «Venció 17:55» en rojo, en casos abiertos. El servicio aún no lo calcula (llegará con el SLA de Eventos), así que hoy casi siempre viene vacío y no se muestra. |
| `reported_by` | ID del solicitante. |
| `created_at`, `updated_at`, `closed_at`, `resolved_at` | Hora del renglón, hora del aviso de escalamiento e indicadores de «cerrados hoy». |

**Errores** (`src/api/client.ts`):
- cada petición se corta a los 15 s;
- sin red o con el tiempo agotado, la vista muestra «No hay conexión con el servicio…» con **Reintentar**;
- si el servicio rechaza una acción (por ejemplo, una transición no permitida), se muestra su mensaje: en el aviso de la página o, en el alta, dentro del modal.

## 6. Lo que todavía no guarda el servicio

El contrato v1 de Incidencias no tiene estos datos, así que la vista los conserva solo durante la sesión. El modal lo avisa al usuario.

| Dato | Qué pasa hoy |
|---|---|
| Canal (Email / Teléfono) | Se muestra en la sesión; al recargar, todos aparecen como Email. |
| Nombre del solicitante | Se muestra en la sesión; al recargar se ve el ID (`reported_by`). |
| Evidencia | No se sube; solo queda la marca «Evidencia adjunta» durante la sesión. |
| «Marcar como llamado» | Queda en memoria; al recargar, el aviso vuelve a «Pendiente de llamada». |

Para guardarlos hace falta extender el contrato (`contracts/incidents/openapi.yaml`) y el servicio.

## 7. Cómo probarlo

**Pruebas automáticas** (sin backend):

```bash
cd frontend
npm test -- src/features/incidents src/api/incidents.test.ts   # vista contra un backend falso con la forma del contrato y sus transiciones
npm run e2e                                                     # en navegador: camino feliz (crear, escalar y cerrar) y diseño responsivo a 375, 768 y 1280 px (ver e2e/README.md)
```

**Contra el servicio real en local:**
1. Levanta el stack desde la raíz del repo con `make up`. El login necesita Accesos; Incidencias responde en el puerto 8004.
2. Si quieres datos de ejemplo, carga los 4 incidentes del fixture del servicio dentro del contenedor (con Docker, cambia `podman` por `docker`):

   ```bash
   podman compose -p help-chair -f platform/deploy/local/compose.yaml exec incidents python manage.py loaddata incidentes_ejemplo
   ```

   Si en lugar del stack corres el servicio suelto con `make run` en `services/incidents`, usa `make seed`.
3. `cd frontend && npm run dev` y abre `http://empresa-demo.localhost:5173`. `*.localhost` funciona como el subdominio de una empresa.
4. Inicia sesión con un usuario de Accesos que tenga `tickets:atender` y abre **Incidencias**.
