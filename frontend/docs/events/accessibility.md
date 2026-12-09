# Reporte de Accesibilidad WCAG 2.1 AA — Módulo de Gestión de Eventos (#155)

- **Fecha:** 2026-11-30
- **Alcance:** `EventsPage` (`frontend/src/features/events/EventsPage.tsx`) y `EventDetailModal` (`frontend/src/features/events/EventDetailModal.tsx`)
- **Herramienta ejecutada:** `axe-core` (reglas `wcag2a`, `wcag2aa`, `wcag21a`, `wcag21aa`, `best-practice`) sobre la vista local en Microsoft Edge Headless (`1280×900`) + pruebas unitarias de teclado/foco en Vitest.

---

## 1. Hallazgos encontrados y corregidos en Eventos

| Categoría WCAG                      | Hallazgo original                                                                                                                                                                   | Corrección aplicada                                                                                                                                                                |
| ----------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **1.4.3 Contraste (AA)**            | `text-slate-400` sobre blanco (`2.56:1`) en horas de la tabla y guion de destino vacío; `text-slate-500` sobre `bg-slate-50` (`4.48:1`) en encabezados `<thead>` y caja de mensaje. | Ajustado a `text-slate-600` (`≥ 6.8:1` sobre `slate-50` y `≥ 7.0:1` sobre blanco).                                                                                                 |
| **1.4.3 Contraste (AA)**            | Tarjetas de filtro activas (`bg-amber-600`, `bg-red-600`, `bg-blue-600`) con texto blanco y `opacity-75` caían por debajo de `4.5:1`.                                               | Cambiadas a `bg-blue-700`, `bg-amber-800` y `bg-red-700` sin `opacity-75` (`text-slate-100`, contraste `> 6.4:1`).                                                                 |
| **2.1.2 / 2.4.3 Foco en modal**     | `EventDetailModal` no movía el foco al abrirse, permitía que `Tab` escapara al fondo y no restauraba el foco al cerrar.                                                             | Implementado foco inicial en el diálogo, **trampa de foco (`Tab` / `Shift+Tab`)**, cierre con `Escape` y **restauración de foco** al botón disparador al cerrar.                   |
| **2.4.4 Propósito de enlace/botón** | Todos los botones de fila se anunciaban simplemente como `"Ver"`.                                                                                                                   | Añadido `aria-label="Ver detalle de <título del evento>"` en cada fila.                                                                                                            |
| **2.4.7 Foco visible**              | Botones de filtro por severidad sin anillo de foco explícito.                                                                                                                       | Añadido `focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2` y `aria-pressed`.                                                                            |
| **1.3.1 / 4.1.3 Semántica**         | Íconos decorativos sin `aria-hidden="true"`, tablas sin `scope="col"` ni `aria-label`, y estados de carga/conteo sin región viva.                                                   | Añadido `aria-hidden="true"` a todos los íconos decorativos, `scope="col"` y `aria-label` en tablas, `role="status"` en carga y `aria-live="polite"` en el contador de resultados. |

---

## 2. Resultado de la auditoría `axe-core` post-corrección

### Vista `EventsPage` + `EventDetailModal`

- **Violaciones propias del módulo de Eventos:** **0**
- **Reglas aprobadas:** **30** (`passesCount: 30`, `incompleteCount: 0`)

### Hallazgos detectados fuera de Eventos (Layout compartido `ServiceDeskLayout.tsx`)

Durante el escaneo completo de la página se detectaron 2 hallazgos heredados del layout global (fuera del alcance de Eventos, para seguimiento del equipo en `#155`):

1. `color-contrast` (serious): `.text-slate-500.text-xs` sobre fondo oscuro `#0f172a` en la barra lateral (`3.75:1`, requiere `≥ 4.5:1`).
2. `region` (moderate): un elemento `<section>` en el layout fuera de landmarks (`<main>`).

---

## 3. Verificación automatizada

- `npm run test -- --run src/features/events/EventsPage.test.tsx`: **4/4 pruebas en verde**, incluyendo verificación de `aria-pressed`, `aria-modal="true"`, trampa de foco con `Tab`, cierre con `Escape` y restauración de foco al botón origen.
