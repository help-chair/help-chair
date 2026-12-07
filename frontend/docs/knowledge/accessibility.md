# Reporte de Accesibilidad WCAG 2.1 AA — Base de Conocimiento (#155, #157)

- **Fecha:** 2026-12-03
- **Alcance:** `KnowledgePage`, `ArticleList`, `ArticleView` (`frontend/src/features/knowledge/`).

## 1. Hallazgos corregidos

| Categoría WCAG                    | Hallazgo original                                                                                                                                                      | Corrección aplicada                                   |
| --------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------- |
| **1.4.3 Contraste (AA)**          | Metadatos de tarjetas (`ArticleList`), metadatos del artículo (`ArticleView`) y textos secundarios/vacíos de `KnowledgePage` usaban `text-slate-500`.                  | Cambiado a `text-slate-600` (`≥ 7.2:1` sobre blanco). |
| **2.1.1 / 4.1.2 Teclado y roles** | Buscador `role="search"` con `<label>` accesible, filtros de categoría con `aria-pressed`, carga con `aria-busy="true"` y lista de artículos con tarjetas responsivas. | Verificado en código y pruebas unitarias.             |

## 2. Diseño responsivo (#157)

- La vista usa tarjetas apilables (`ArticleList`), barra de búsqueda `flex-col sm:flex-row` y chips de categoría con `flex-wrap`, adaptándose a `375`, `768` y `1280 px` sin desbordamiento horizontal.

## 3. Verificación automatizada

- `npm run test -- --run src/features/knowledge`: todas las pruebas en verde.
- `npm run lint`, `npm run typecheck`, `npx prettier --check` y `npm run build`: sin errores.
