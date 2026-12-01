# Gestión de Incidencias (Equipo 4 · Incident Management)

Vista del Service Desk donde los agentes registran, clasifican, escalan y cierran incidentes. Todos los datos salen de **`services/incidents`** con el contrato [`contracts/incidents/openapi.yaml`](../../../contracts/incidents/openapi.yaml). No hay datos de ejemplo en la app.

- Se abre desde el menú lateral → **Incidencias** (necesita el permiso `tickets:atender`).
- Diseño en Figma: [`frontend/DESIGN.md`](../../DESIGN.md), página «02. Gestión de Incidencias».
- Accesibilidad WCAG 2.1 AA (auditoría con axe-core, teclado y lector de pantalla): [`accessibility.md`](accessibility.md).

## 1. Capturas

Tomadas de la app real a 1440 px el 30-nov-2026, con datos de prueba que tienen la forma del contrato.

| Captura | Qué muestra |
|---|---|
| [`gestion-incidencias.png`](gestion-incidencias.png) | Vista principal: indicadores, tabla con el estado ITIL, el agente asignado, el servicio afectado y el SLA, y los avisos de escalamiento |
| [`modal-nuevo-ticket.png`](modal-nuevo-ticket.png) | Modal «Abrir ticket» con la prioridad calculada (impacto alto × urgencia alta = P1 · Crítica) |
| [`incidente-registrado-y-escalado.png`](incidente-registrado-y-escalado.png) | Incidente recién registrado (resaltado arriba) y escalado a Nivel 2, con su aviso |
| [`incidencias-sin-registros.png`](incidencias-sin-registros.png) | Estado vacío: invita a registrar el primer incidente |
| [`incidencias-error-conexion.png`](incidencias-error-conexion.png) | Error de conexión con el servicio y botón **Reintentar** |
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

## 3. Archivos

| Archivo | Responsabilidad |
|---|---|
| [`src/api/incidents.ts`](../../src/api/incidents.ts) | Cliente HTTP y tipos del contrato (`Incident`, `IncidentStatus`, …): `listarIncidentes`, `crearIncidente`, `actualizarIncidente`. |
| [`src/features/incidents/IncidentsPage.tsx`](../../src/features/incidents/IncidentsPage.tsx) | Página del módulo: arma la vista, muestra avisos y los estados de carga, vacío y error. |
| [`src/features/incidents/useTickets.ts`](../../src/features/incidents/useTickets.ts) | Estado del módulo y acciones (cargar, crear, escalar, cerrar, marcar llamada). Cada acción espera la respuesta del servicio y devuelve éxito o el mensaje de error. |
| [`src/features/incidents/api.ts`](../../src/features/incidents/api.ts) | Traduce el contrato a la vista y viceversa: paginación, alta, escalamiento y cierre por transiciones. |
| [`src/features/incidents/types.ts`](../../src/features/incidents/types.ts) | Tipos de la vista (`Ticket`, `Escalation`, `NewTicketInput`). |
| [`src/features/incidents/data.ts`](../../src/features/incidents/data.ts) | Catálogos y cálculos: etiquetas de urgencia, impacto, prioridad y estado ITIL; matriz de prioridad; indicadores; formatos de fecha. |
| [`src/features/incidents/TicketTable.tsx`](../../src/features/incidents/TicketTable.tsx) | Tabla con filtros, estado ITIL, SLA, nivel y acciones. |
| [`src/features/incidents/MetricsRow.tsx`](../../src/features/incidents/MetricsRow.tsx) | Fila de indicadores. |
| [`src/features/incidents/EscalationPanel.tsx`](../../src/features/incidents/EscalationPanel.tsx) | Avisos de escalamiento. |
| [`src/features/incidents/NewTicketModal.tsx`](../../src/features/incidents/NewTicketModal.tsx), [`EvidenceDropzone.tsx`](../../src/features/incidents/EvidenceDropzone.tsx) | Modal «Abrir ticket» y carga de evidencia. |
| [`src/App.tsx`](../../src/App.tsx) | Monta la página y le pasa el ID del agente de la sesión (`agenteId`). |

## 4. Conexión con el backend (`services/incidents`)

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

## 5. Lo que todavía no guarda el servicio

El contrato v1 de Incidencias no tiene estos datos, así que la vista los conserva solo durante la sesión. El modal lo avisa al usuario.

| Dato | Qué pasa hoy |
|---|---|
| Canal (Email / Teléfono) | Se muestra en la sesión; al recargar, todos aparecen como Email. |
| Nombre del solicitante | Se muestra en la sesión; al recargar se ve el ID (`reported_by`). |
| Evidencia | No se sube; solo queda la marca «Evidencia adjunta» durante la sesión. |
| «Marcar como llamado» | Queda en memoria; al recargar, el aviso vuelve a «Pendiente de llamada». |

Para guardarlos hace falta extender el contrato (`contracts/incidents/openapi.yaml`) y el servicio.

## 6. Cómo probarlo

**Pruebas automáticas** (sin backend):

```bash
cd frontend
npm test -- src/features/incidents src/api/incidents.test.ts   # vista contra un backend falso con la forma del contrato y sus transiciones
npm run e2e                                                     # camino feliz en navegador: crear, escalar y cerrar (ver e2e/README.md)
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
