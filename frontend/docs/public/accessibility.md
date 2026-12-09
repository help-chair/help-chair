# Reporte de Accesibilidad WCAG 2.1 AA — Sitio Público y Activación (#155, #157)

- **Fecha:** 2026-12-03
- **Alcance:** `LandingPage`, `PublicLayout`, `RegisterPage`, `StatusPage`, `SubdomainClaim`, `DashboardPreview` (`frontend/src/features/public/`) y `ActivatePage` (`frontend/src/features/desk/`).

## 1. Hallazgos corregidos

| Categoría WCAG                    | Hallazgo original                                                                                                                                                                                                                                                       | Corrección aplicada                                                                                                                                                              |
| --------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **1.4.3 Contraste (AA)**          | `text-slate-500` / `text-slate-400` en `StatusPage` (pasos pendientes, sub-pasos, barra de avance, pie de spam), `RegisterPage`, `SubdomainClaim`, `LandingPage`, `PublicLayout`, `DashboardPreview` y `ActivatePage` (botón mostrar contraseña y lista de requisitos). | Cambiado a `text-slate-600` (`≥ 7.2:1` sobre blanco). Se mantiene `text-slate-400` únicamente dentro de la barra lateral oscura (`bg-slate-900`, `7.4:1`) de `DashboardPreview`. |
| **1.3.1 Encabezados y Landmarks** | `<h1>` anidado dentro de `<CardTitle>` (`role="heading" aria-level="3"`) en `RegisterPage`, `VerifyPage` y `StatusPage`; enlaces de producto del footer sin `<nav>`.                                                                                                    | Se renderiza `<h1>` directamente en `<CardHeader>` sin anidar encabezados ARIA, y se envuelve la columna **Producto** del footer en `<nav aria-label="Secciones del producto">`. |
| **2.4.7 Foco visible**            | Enlaces sin estilo `focus-visible` explícito en `LandingPage` (_Entrar a mi empresa_) y `PublicSite` (404 _Volver al inicio_).                                                                                                                                          | Agregado `focus-visible:outline` con el token `primary`.                                                                                                                         |
| **1.3.1 Encabezados y jerarquía** | `<h1>` anidado dentro de `<CardTitle>` (`role="heading" aria-level="3"`) en `RegisterPage`, `VerifyPage` y `StatusPage`; salto de `<h1>` a nivel 3 (`<CardTitle>`) en `EnterPage`.                                                                                      | Se renderiza `<h1>` directamente en `<CardHeader>` sin anidar encabezados ARIA, y se usa `<h2>` en las tarjetas de `EnterPage`.                                                  |
| **2.4.7 Foco visible**            | Enlace 404 (_Volver al inicio_) en `PublicSite` sin estilo `focus-visible` explícito.                                                                                                                                                                                   | Agregado `focus-visible:outline` con el token `primary`.                                                                                                                         |

## 2. Diseño responsivo (#157)

- Formularios, barra de progreso, pasos de aprovisionamiento y tarjetas de la landing se adaptan a `375`, `768` y `1280 px` sin desbordamiento horizontal.

## 3. Verificación automatizada

- `npm run test -- --run src/features/public src/features/desk`: todas las pruebas en verde.
- `npm run lint`, `npm run typecheck`, `npx prettier --check` y `npm run build`: sin errores.
