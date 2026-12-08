# Reporte de Accesibilidad WCAG 2.1 AA — Gestión de Accesos (#155, #157)

- **Fecha:** 2026-12-03
- **Alcance:** `UsersPage`, `LoginPage`, `OnboardingWizard` (`frontend/src/features/access/`).

## 1. Hallazgos corregidos

| Categoría WCAG               | Hallazgo original                                                                                                                                                                                                                                  | Corrección aplicada                                                                |
| ---------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------- |
| **1.4.3 Contraste (AA)**     | `text-slate-500` en encabezados de tabla, correos, descripciones de roles, fechas, pasos y mensajes vacíos; `text-slate-400` en el botón de mostrar contraseña (`LoginPage`), pasos pendientes (`OnboardingWizard`) y `"Tu cuenta"` (`UsersPage`). | Cambiado a `text-slate-600` (`≥ 6.8:1` sobre `slate-50` y `≥ 7.2:1` sobre blanco). |
| **4.1.3 Mensajes de estado** | `"Cargando usuarios…"` y `"Cargando departamentos…"` sin región viva.                                                                                                                                                                              | Añadido `role="status"` y `aria-live="polite"`.                                    |
| **1.3.1 / 2.4.7 / 4.1.2**    | Tabla con `<caption className="sr-only">`, `scope="col"`, controles `<Select>` con `aria-label` por usuario, e íconos decorativos con `aria-hidden="true"`.                                                                                        | Verificado en código y pruebas unitarias.                                          |

## 2. Diseño responsivo (#157)

- `UsersPage` usa `useMediaQuery(ESCRITORIO)`: debajo de `1024 px` muestra una lista de tarjetas (`<ul aria-label="Usuarios, roles y estado de su cuenta">`) con departamento, rol, estado, último acceso y acciones sin scroll horizontal; desde `1024 px` muestra la tabla completa.

## 3. Verificación automatizada

- `npm run test -- --run src/features/access`: todas las pruebas en verde, incluyendo la vista de tarjetas `< 1024 px`.
- `npm run lint`, `npm run typecheck`, `npx prettier --check` y `npm run build`: sin errores.
