# Reporte de Accesibilidad WCAG 2.1 AA — Gestión de Problemas (#155, #157)

- **Fecha:** 2026-12-03
- **Alcance:** `ProblemsPage`, `ProblemTable`, `ProblemDetail`, `ProblemLifecycle`, `ProblemMetrics`, `ProblemModals`, `KnownErrorList` (`frontend/src/features/problems/`).

## 1. Hallazgos corregidos

| Categoría WCAG            | Hallazgo original                                                                                                                                                                                                                  | Corrección aplicada                                                                |
| ------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------- |
| **1.4.3 Contraste (AA)**  | `text-slate-500` sobre blanco (`4.76:1`) y sobre `bg-slate-50` (`4.48:1`) en encabezados de tabla, metadatos, métricas, definiciones (`<dt>`) y mensajes vacíos; `text-slate-400` en pasos pendientes de `ProblemLifecycle`.       | Cambiado a `text-slate-600` (`≥ 6.8:1` sobre `slate-50` y `≥ 7.2:1` sobre blanco). |
| **1.3.1 / 2.4.3 / 4.1.2** | Tabla con `<caption>`, `scope="col"`, `aria-label` descriptivo por fila (`Ver análisis de PRB-…`), modales con `@/components/ui/modal` (trampa de foco, `Escape` y retorno de foco) e íconos decorativos con `aria-hidden="true"`. | Verificado en código y pruebas unitarias.                                          |

## 2. Diseño responsivo (#157)

- `ProblemTable` usa `useMediaQuery(ESCRITORIO)`: debajo de `1024 px` muestra una lista de tarjetas (`<ul aria-label="Problemas registrados">`) sin scroll horizontal; desde `1024 px` muestra la tabla completa.

## 3. Verificación automatizada

- `npm run test -- --run src/features/problems`: todas las pruebas en verde, incluyendo la vista de tarjetas `< 1024 px`.
- `npm run lint`, `npm run typecheck`, `npx prettier --check` y `npm run build`: sin errores.
