# Reporte de Accesibilidad WCAG 2.1 AA — Sitio Público y Activación (#155, #157)

- **Fecha:** 2026-12-03
- **Alcance:** `LandingPage`, `PublicLayout`, `RegisterPage`, `StatusPage`, `SubdomainClaim`, `DashboardPreview` (`frontend/src/features/public/`) y `ActivatePage` (`frontend/src/features/desk/`).

## 1. Hallazgos corregidos

| Categoría WCAG           | Hallazgo original                                                                                                                                                                                                                                                       | Corrección aplicada                                                                                                                                                              |
| ------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **1.4.3 Contraste (AA)** | `text-slate-500` / `text-slate-400` en `StatusPage` (pasos pendientes, sub-pasos, barra de avance, pie de spam), `RegisterPage`, `SubdomainClaim`, `LandingPage`, `PublicLayout`, `DashboardPreview` y `ActivatePage` (botón mostrar contraseña y lista de requisitos). | Cambiado a `text-slate-600` (`≥ 7.2:1` sobre blanco). Se mantiene `text-slate-400` únicamente dentro de la barra lateral oscura (`bg-slate-900`, `7.4:1`) de `DashboardPreview`. |

## 2. Diseño responsivo (#157)

- Formularios, barra de progreso, pasos de aprovisionamiento y tarjetas de la landing se adaptan a `375`, `768` y `1280 px` sin desbordamiento horizontal.

## 3. Verificación automatizada

- `npm run test -- --run src/features/public src/features/desk`: todas las pruebas en verde.
- `npm run lint`, `npm run typecheck`, `npx prettier --check` y `npm run build`: sin errores.
