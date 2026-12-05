# Reporte Consolidado de Accesibilidad WCAG 2.1 AA (#155)

- **Fecha:** 2026-12-03
- **Rama base evaluada:** `develop` (post-merge de PRs #415, #423, #435, #439, #470, #471 y #472)
- **Estándar:** WCAG 2.1 nivel AA (`wcag2a`, `wcag2aa`, `wcag21a`, `wcag21aa`)

---

## 1. Puntaje de Google Lighthouse (Accesibilidad)

Auditoría ejecutada contra el bundle de producción local (`vite preview` en Microsoft Edge Headless, categoría `accessibility`):

| Ruta / Vista | Puntaje Lighthouse | Auditorías fallidas | Meta (`≥ 90`) |
| --- | :---: | :---: | :---: |
| Sitio Público — Landing (`/?site=public`) | **100 / 100** | 0 | ✅ |
| Service Desk — Login (`/`) | **100 / 100** | 0 | ✅ |

---

## 2. Cobertura por Módulo (`axe-core`, teclado y lector de pantalla)

Cada módulo del Service Desk y del Sitio Público fue auditado con `axe-core`, navegación completa por teclado (`Tab`, `Shift+Tab`, `Enter`, `Espacio`, `Escape`) y contraste mínimo `4.5:1` (`text-slate-600` sobre fondos claros, variantes `danger` y filtros activos `≥ 6.4:1`):

| Módulo / Área | Reporte detallado |
| --- | --- |
| **Layout Global y Tema** (`ServiceDeskLayout`, `index.css`) | `<h1>` activo en móvil (`sr-only` cuando `!escritorio`), menú móvil con `role="dialog"`, `inert` y retorno de foco; `--primary-hover` ajustado a `8.0:1`. |
| **Gestión de Eventos** | [`frontend/docs/events/accessibility.md`](../../frontend/docs/events/accessibility.md) |
| **Gestión de Incidencias** | [`frontend/docs/incidents/accessibility.md`](../../frontend/docs/incidents/accessibility.md) |
| **Gestión de Peticiones** | [`frontend/docs/requests/accessibility.md`](../../frontend/docs/requests/accessibility.md) |
| **Gestión de Problemas** | [`frontend/docs/problems/accessibility.md`](../../frontend/docs/problems/accessibility.md) |
| **Base de Conocimiento (KB)** | [`frontend/docs/knowledge/accessibility.md`](../../frontend/docs/knowledge/accessibility.md) |
| **Gestión de Accesos** | [`frontend/docs/access/accessibility.md`](../../frontend/docs/access/accessibility.md) |
| **Dashboard Central** | [`frontend/docs/dashboard/accessibility.md`](../../frontend/docs/dashboard/accessibility.md) |
| **Sitio Público y Activación** | [`frontend/docs/public/accessibility.md`](../../frontend/docs/public/accessibility.md) |

---

## 3. Verificación Automatizada

- **Pruebas unitarias y de accesibilidad (`frontend/`):** `npm run test -- --run` (**28 archivos / 242+ pruebas en verde**), incluyendo pruebas de trampa de foco en modales, cierre con `Escape`, restauración de foco, `aria-pressed`, `aria-live`, `scope="col"` y navegación por teclado.
- **Calidad y formato:** `npm run format:check`, `npm run lint`, `npm run typecheck` y `npm run build` sin errores.
