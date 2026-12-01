# Reporte de accesibilidad WCAG 2.1 AA — Módulo de Gestión de Incidencias (#155)

- **Fecha:** 2026-11-30
- **Alcance:** vista de Incidencias (`frontend/src/features/incidents/`): `IncidentsPage`, `TicketTable`, `MetricsRow`, `EscalationPanel`, `NewTicketModal` y `EvidenceDropzone`. El layout compartido (`ServiceDeskLayout`), el menú móvil y el reporte global de Lighthouse no entran aquí: tienen su propio responsable en #155.
- **Herramientas:** `axe-core` 4.14.1 (reglas `wcag2a`, `wcag2aa`, `wcag21a`, `wcag21aa` y `best-practice`) en Chromium sin interfaz (Playwright, 1440 × 1000), sobre la app real con datos de prueba con la forma de `contracts/incidents/openapi.yaml`; más pruebas de teclado y de lector de pantalla en Vitest.
- **Guía aplicada:** la del PR #415 (Eventos) y `frontend/AGENTS.md`, sección 9.

---

## 1. Hallazgos y correcciones

| Criterio WCAG                | Hallazgo                                                                                                                                                                                                                                                                                         | Corrección                                                                         |
| ---------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------- |
| **1.4.3 Contraste (AA)**     | 19 textos con `text-slate-500` sobre fondo blanco (4.76:1) y sobre `bg-slate-50` (4.55:1) en: encabezado de la tabla, metadatos de las filas, indicadores, avisos de escalamiento, modal y zona de evidencia. Pasaban el mínimo por poco, pero no cumplían el estándar del equipo (`AGENTS.md`). | Cambiados a `text-slate-600`: 7.58:1 sobre blanco y 7.24:1 sobre `slate-50`.       |
| **4.1.3 Mensajes de estado** | «Cargando incidentes…» no se anunciaba a los lectores de pantalla.                                                                                                                                                                                                                               | `role="status"` en el estado de carga.                                             |
| **4.1.3 Mensajes de estado** | Al filtrar la tabla por estado o prioridad no se anunciaba cuántos casos quedaban.                                                                                                                                                                                                               | Región `aria-live="polite"` (oculta a la vista) con «Mostrando N de M incidentes». |

**Lo que ya cumplía y se verificó:**

| Criterio WCAG                      | Cómo lo cumple                                                                                                                                                                                                                                                         |
| ---------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1.3.1 Información y relaciones     | Tabla con `<caption>` y `scope="col"` en cada encabezado; campos del modal con `<label>` (`Field`), `aria-describedby` hacia ayuda y error, y `aria-invalid` en los campos con error.                                                                                  |
| 1.1.1 Contenido no textual         | Todos los íconos decorativos llevan `aria-hidden="true"`. El ícono del estado vacío usa `text-slate-400`, pero al ser decorativo no se le exige contraste.                                                                                                             |
| 2.1.1 / 2.1.2 Teclado              | Todo se opera con `Tab`, `Enter`, `Espacio` y `Escape`: filtros (`<select>`), «Nuevo ticket», Escalar, Cerrar, «Marcar como llamado», «Cerrar aviso», canal (radios), listas de impacto y urgencia, y la zona de evidencia (su `input` de archivo recibe el foco).     |
| 2.4.3 / 2.4.7 Orden y foco visible | El modal usa `@/components/ui/modal`: foco inicial en «ID del solicitante», trampa de foco (`Tab` / `Shift+Tab`), cierre con `Escape` y regreso del foco a «Nuevo ticket». Los controles muestran `focus-visible:ring-2`; la zona de evidencia, `focus-within:ring-2`. |
| 2.4.6 / 2.5.3 Etiquetas            | Los botones repetidos por fila se anuncian con el código del incidente: «Escalar INC-000049», «Cerrar INC-000049», «Marcar como llamado INC-000045 (Nivel 2)», «Quitar `<archivo>`».                                                                                   |
| 3.3.1 / 3.3.3 Errores              | Al enviar con errores, cada campo muestra su mensaje y el foco va al primero inválido; el rechazo del servicio aparece en `role="alert"` dentro del modal.                                                                                                             |
| 4.1.2 Nombre, función y valor      | El modal es `role="dialog"` con `aria-modal="true"` y nombre «Abrir ticket»; la prioridad calculada es un `<output>` con su etiqueta, que anuncia el cambio cuando se mueven el impacto o la urgencia.                                                                 |
| 4.1.3 Mensajes de estado           | Los avisos de cada acción (escalar, cerrar, registrar, llamar) van en una región `role="status"`; el error de carga, en `role="alert"`.                                                                                                                                |

---

## 2. Resultado de `axe-core` después de las correcciones

| Escenario                          | Violaciones del módulo | Violaciones del layout | Reglas aprobadas |
| ---------------------------------- | ---------------------- | ---------------------- | ---------------- |
| Lista con incidentes               | **0**                  | 0                      | 41               |
| Modal «Abrir ticket»               | **0**                  | 0                      | 46               |
| Modal con errores de validación    | **0**                  | 0                      | 46               |
| Después de escalar (aviso visible) | **0**                  | 0                      | 42               |
| Estado vacío                       | **0**                  | 0                      | 29               |
| Error de conexión                  | **0**                  | 0                      | 29               |

**Revisado a mano** (axe lo marca como «incompleto» porque no puede medir el fondo):

- **Banner con degradado** (`from-indigo-700` … `to-slate-900`). Se midió contra el extremo más claro, `indigo-700`:
  - título blanco: 7.9:1;
  - descripción `indigo-100`: 6.41:1;
  - botón «Nuevo ticket» (blanco sobre `white/10`): 6.31:1.

  Todos superan 4.5:1.

- **Nota del modal** sobre los datos que el servicio no guarda: axe no la mide porque otro elemento la cubre en parte. Ahora es `text-slate-600` sobre blanco: 7.58:1.

---

## 3. Pruebas automatizadas

`npm test -- src/features/incidents` (22 pruebas en verde). Las de accesibilidad:

- **Teclado:** `Enter` en «Nuevo ticket» abre el modal con el foco en el primer campo. `Tab` y `Shift+Tab`, repetidos 25 veces, nunca sacan el foco del diálogo. `Escape` lo cierra y devuelve el foco a «Nuevo ticket».
- **Teclado:** escalar un incidente con `Enter` desde su botón envía el `PATCH` y actualiza el nivel.
- **Lector de pantalla:** la carga tiene `role="status"`, y al filtrar se actualiza «Mostrando N de M incidentes» (`aria-live="polite"`).
- **Formularios:** el foco va al primer campo inválido y el modal conserva lo capturado si el servicio rechaza el alta.

Además, la prueba E2E `frontend/e2e/camino-feliz.spec.ts` recorre el módulo con selectores por rol y nombre accesible, igual que un lector de pantalla.

---

## 4. Cómo repetir la auditoría

1. `cd frontend && npm run dev`, y entra a `http://empresa-demo.localhost:5173` con un usuario que tenga `tickets:atender`. Sin backend, usa el modo local de las pruebas E2E (`frontend/e2e/README.md`).
2. Abre **Incidencias** y pasa la extensión **axe DevTools**, o **Lighthouse → Accesibilidad** en las herramientas de desarrollo de Chrome o Edge. Lighthouse usa las mismas reglas de axe-core.
3. Repite con el modal abierto, con errores de validación, con la lista vacía y sin conexión con el servicio.

## 5. Fuera del alcance de este reporte

- **Layout compartido, menú móvil y reporte global de Lighthouse ≥ 90:** a cargo del responsable designado en #155. El reporte consolidado va en `docs/reports/`.
- **Pantallas de otros módulos:** cada quien las audita en su `frontend/docs/<modulo>/accessibility.md`.
