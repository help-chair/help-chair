# Reporte de Accesibilidad WCAG 2.1 AA — Módulo de Gestión de Peticiones (#155)

- **Fecha:** 2026-12-01
- **Alcance:**
  - `RequestsPage` y sus vistas: catálogo, formulario, **Mis peticiones** y **Cola de atención** (`frontend/src/features/requests/`).
  - La encuesta de satisfacción y el diálogo de cancelación (`frontend/src/components/closure/`).
- **Herramienta ejecutada:** `axe-core` 4.10.3, con las reglas `wcag2a`, `wcag2aa`, `wcag21a`, `wcag21aa` y `best-practice`, en Google Chrome headless (Playwright).
  - Datos reales de `services/requests` (local), una petición en cada estado.
  - Anchos de **1280**, **768** y **375 px**.
  - Pruebas unitarias de teclado y foco con Vitest.

---

## 1. Hallazgos encontrados y corregidos en Peticiones

| Categoría WCAG                      | Hallazgo original                                                                                                                                                                                                                                                                                                                                        | Corrección aplicada                                                                                                                                                                                                                                                     |
| ----------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **1.4.3 Contraste (AA)**            | Varios textos en `text-slate-400` (2.6:1) o `text-slate-500` (4.8:1 en blanco, pero 4.48:1 en `slate-50`): categoría del servicio en el catálogo, la tarjeta y la cola; folio, fecha y solicitante; encabezados de la tabla; pasos pendientes y descripción de la línea de vida; etiquetas del resumen; «Volver al catálogo»; «(4 de 5)» de la encuesta. | Todo a `text-slate-600` (7.6:1 en blanco, 7.2:1 en `slate-50`). Los pasos pendientes de la línea de vida pasan a `slate-600` con borde `slate-300`, y siguen distinguiéndose de los completados (`slate-900`) también por el ícono y por el texto oculto «(pendiente)». |
| **1.4.3 Contraste (AA)**            | El contador de la sección activa («Mis peticiones **6**») era texto blanco sobre `bg-white/20` encima del índigo: **4.1:1**.                                                                                                                                                                                                                             | Fondo blanco con texto `text-primary`: **6.1:1**.                                                                                                                                                                                                                       |
| **1.4.3 Contraste (AA)**            | El botón rojo **Cancelar petición** (variante `danger` del UI Kit) era blanco sobre `#ef4444`: **3.8:1**.                                                                                                                                                                                                                                                | La variante `danger` de `components/ui/button.tsx` pasa a `bg-red-700` (**6.5:1**), el mismo tono que usó Eventos. Hoy solo la usa este módulo.                                                                                                                         |
| **1.3.1 Información y relaciones**  | La tabla de la cola no tenía nombre ni `scope` en los encabezados.                                                                                                                                                                                                                                                                                       | `aria-label="Cola de atención de peticiones"` en la `<table>` y `scope="col"` en cada `<th>`. Las celdas vacías de departamento se leen como «Sin departamento».                                                                                                        |
| **2.4.6 / 4.1.2 Botones repetidos** | Cada tarjeta tenía un botón **Cancelar petición** idéntico, y los botones de la encuesta («Calificar y cerrar petición», «No quedó resuelta: reabrir») no decían de qué petición eran.                                                                                                                                                                   | `aria-label="Cancelar petición REQ-3F2A9C4E"` con el folio, más `aria-describedby` al título de la tarjeta. Los botones de la encuesta se describen con su título, que incluye el folio y el servicio.                                                                  |
| **4.1.3 Mensajes de estado**        | «Cargando peticiones…» y los contadores (resumen y resultados de la cola) cambiaban sin anunciarse.                                                                                                                                                                                                                                                      | `role="status"` en la carga; `aria-live="polite"` en el resumen y en el contador «N peticiones de M» de la cola.                                                                                                                                                        |
| **1.4.10 Reflow / 1.3.1**           | En móvil, la cola era una tabla de 640 px con scroll horizontal y el folio (UUID de 36 caracteres) ocupaba casi todo el ancho.                                                                                                                                                                                                                           | Debajo de 1024 px la cola se muestra como lista de tarjetas (`<ul aria-label="Cola de atención de peticiones">`). El folio se muestra corto (`REQ-3F2A9C4E`), con el UUID completo en `title`.                                                                          |

---

## 2. Resultado de la auditoría `axe-core` después de corregir

| Vista                                        | Ancho     | Violaciones del módulo | Reglas aprobadas |
| -------------------------------------------- | --------- | ---------------------- | ---------------- |
| Catálogo de servicios                        | 1280      | **0**                  | 38               |
| Formulario con errores de validación         | 1280      | **0**                  | 34               |
| Mis peticiones (todos los estados)           | 1280      | **0**                  | 34               |
| Encuesta de satisfacción (petición resuelta) | 1280      | **0**                  | 35               |
| Diálogo «Cancelar petición» abierto          | 1280      | **0**                  | 41               |
| Cola de atención (tabla)                     | 1280      | **0**                  | 41               |
| Cola de atención (tarjetas)                  | 768 / 375 | **0**                  | 36               |
| Mis peticiones                               | 768 / 375 | **0**                  | 32               |

- **Sin scroll horizontal** en ningún ancho (`scrollWidth` ≤ ancho de la ventana).
- **Revisión manual de lo que axe marcó «incompleto»:**
  - El contador de la sección activa (texto muy corto para medirlo): ya mide 6.1:1.
  - El campo de comentario de la encuesta, tapado un momento por el encabezado fijo al hacer scroll.

### Hallazgos fuera de Peticiones (para seguimiento del equipo en #155)

1. **`page-has-heading-one` (moderate), en el layout compartido `ServiceDeskLayout.tsx`.**
   - El único `<h1>` («Help Chair») vive en el menú lateral, que se oculta debajo de 1024 px. Por eso en móvil y tablet la página no tiene `<h1>`.
   - Propuesta: un `<h1 className="sr-only">` siempre visible para lectores de pantalla, o subir el título del encabezado a `<h1>`.
2. **Contraste del índigo en hover, en el tema global (`src/index.css`).**
   - `--primary-hover` (`239 84% 67%`, `#6467f2`) deja el texto blanco de los botones primarios a **4.4:1** mientras el mouse está encima. En reposo, `--primary` da 6.1:1.
   - Propuesta: un tono más oscuro que el primario, como `238 70% 52%` (**8.0:1**).
   - No se cambió aquí porque afecta a todos los módulos.

---

## 3. Teclado y lectores de pantalla

| Comprobación                                           | Resultado                                                                                                                                                                                                             |
| ------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Recorrido con `Tab` / `Shift+Tab`                      | Sigue el orden visual: secciones → filtros → búsqueda → tarjetas o tabla → acciones. Todos los controles muestran el anillo de foco (`focus-visible:ring-2`).                                                         |
| Filtros (categorías del catálogo y estados de la cola) | Botones con `aria-pressed`.                                                                                                                                                                                           |
| Secciones del módulo                                   | `<nav aria-label="Secciones de Peticiones">` con `aria-current="page"` en la activa.                                                                                                                                  |
| Encuesta                                               | Radios nativos dentro de un `<fieldset>`: se elige con las flechas y cada opción tiene texto («Muy mala» … «Excelente»). Si se envía sin calificación, el error se anuncia (`role="alert"`) y el foco va a la escala. |
| Diálogo «Cancelar petición»                            | `Modal` del UI Kit: `role="dialog"`, `aria-modal`, trampa de foco, cierre con `Escape` y **foco de regreso** al botón que lo abrió. Se comprobó: tras `Escape`, el foco queda en «Cancelar petición REQ-…».           |
| Formulario                                             | Cada campo con su etiqueta (`Field` del UI Kit), errores con `aria-invalid` y `aria-describedby`, y foco al primer campo con error.                                                                                   |
| Línea de vida                                          | Lista ordenada con `aria-current="step"` en el paso actual y el estado de cada paso en texto oculto («completado», «paso actual», «pendiente»).                                                                       |

---

## 4. Verificación automatizada

- `npm run test -- --run src/features/requests src/components/closure src/components/ui`: **32/32 pruebas** en verde. Incluyen:
  - la tabla de la cola con nombre accesible y `scope="col"`;
  - el contador `aria-live`;
  - las tarjetas en lugar de la tabla debajo de 1024 px;
  - el folio corto con el UUID en `title`;
  - el nombre accesible de «Cancelar petición REQ-…»;
  - el foco al primer error de la encuesta y del diálogo.
- `npm run lint`, `npm run typecheck` y `npm run build`: sin errores.
