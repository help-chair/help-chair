# Evidencia de QA Integral · Help Chair Frontend

Validación funcional, visual, responsiva (`1280×800` y `375×812`) y de accesibilidad (**WCAG 2.1 AA**) ejecutada con **Playwright (Microsoft Edge)** contra los 6 microservicios reales del ambiente de testing (`empresa-demo.help-chair.duckdns.org`) más verificación de roles (`agente_n1`, `agente_n2`, `usuario_final`), `OnboardingWizard` y sitio público.

## Resumen de resultados

| Indicador | Resultado |
| :--- | :--- |
| Pruebas unitarias (`vitest`) | **32 archivos / 292 pruebas en verde** |
| Lint, Prettier y TypeScript | **0 errores / 0 advertencias** |
| Build de producción (`vite build`) | **Limpio (0 advertencias)** |
| `console.error` en navegador | **0** |
| `pageerror` no capturados | **0** |
| Respuestas HTTP `5xx` de microservicios | **0** |
| Desbordamientos horizontales (`1280 px` y `375 px`) | **0** |
| Capturas generadas | **33 pantallas y modales** |

---

## Notas operativas del entorno de pruebas

- **Correos de invitación de usuarios (`services/access`):** En el clúster de testing (`platform/deploy/helm/stack/values-testing.yaml`), Plataforma habilita **Mailpit** (`mailpit.enabled: true`, `EMAIL_HOST=mailpit:1025`), un buzón SMTP sandbox interno que captura los correos sin reenviarlos a dominios externos (p. ej. Gmail). Para inspeccionar los correos enviados en testing:
  ```bash
  kubectl -n empresa-demo port-forward svc/mailpit 8025:8025
  # Abrir http://localhost:8025
  ```
  En entornos sin SMTP configurado (`EMAIL_HOST` vacío), `OnboardingWizard` y `UsersPage` muestran automáticamente el enlace único `enlace_activacion` devuelto por `POST /api/access/v1/usuarios`.
- **Registro público de nuevas empresas (`/registro`):** Pendiente de que Plataforma fusione e implemente el backend `platform/gateway/` y el issue `#349` (el frontend ya cumple el contrato `contracts/gateway/openapi.yaml`).

---

## Catálogo de capturas verificadas

### 1. Acceso, Onboarding y Dashboard (KPIs reales)
- [01-login-desktop.png](./01-login-desktop.png) — Inicio de sesión multi-tenant.
- [02-dashboard-admin-real.png](./02-dashboard-admin-real.png) — Dashboard Administrador con KPIs reales sincronizados contra los microservicios.
- [27-onboarding-paso2-enlace.png](./27-onboarding-paso2-enlace.png) — Asistente inicial (Paso 2): invitación con enlace de activación directa en modo sin SMTP.
- [28-onboarding-paso3-limpio.png](./28-onboarding-paso3-limpio.png) — Asistente inicial (Paso 3): confirmación limpia sin avisos internos de desarrollo.
- [29-dashboard-n1-real.png](./29-dashboard-n1-real.png) — Dashboard y Panel de Primera Línea (`agente_n1`) con métricas reales y sin etiqueta simulada.
- [30-dashboard-n2-real.png](./30-dashboard-n2-real.png) — Dashboard y Panel de Área Operativa (`agente_n2`) con incidentes escalados, problemas y servicios reales.
- [31-dashboard-usuario-final.png](./31-dashboard-usuario-final.png) — Dashboard `usuario_final` con conteo real de peticiones y artículos publicados clicables.

### 2. Gestión de Eventos e Integración Inter-Módulos
- [03-events-lista.png](./03-events-lista.png) — Consola de Eventos con filtros y paginación.
- [04-events-detalle-escalamiento.png](./04-events-detalle-escalamiento.png) — Modal de detalle (`createPortal`) con bloque **Escalar o Derivar Evento** hacia Incidencias, Problemas y Peticiones.

### 3. Gestión de Incidencias
- [05-incidents-lista.png](./05-incidents-lista.png) — Listado de incidencias, métricas y SLA.
- [06-incidents-modal-nuevo.png](./06-incidents-modal-nuevo.png) — Modal «Abrir ticket» con matriz Impacto × Urgencia y sin notas técnicas de desarrollo.

### 4. Gestión de Peticiones y Cola de Atención Activa
- [07-requests-catalogo.png](./07-requests-catalogo.png) — Catálogo de servicios alineado (sin doble padding).
- [08-requests-cola-acciones.png](./08-requests-cola-acciones.png) — Cola de atención con acciones reales (`Aprobar`, `Rechazar`, `Atender`, `Resolver`).

### 5. Gestión de Problemas y Base de Conocimiento (KB)
- [09-problems-lista.png](./09-problems-lista.png) — Vista principal de Problemas y KEDB.
- [11-problems-modal-nuevo.png](./11-problems-modal-nuevo.png) — Modal de registro de problema.
- [12-knowledge-lista.png](./12-knowledge-lista.png) — Base de Conocimiento (vista soporte con controles editoriales).
- [13-knowledge-articulo-valoracion.png](./13-knowledge-articulo-valoracion.png) — Lector de artículo con valoración real (`POST /usos/` + `PUT /valoracion/`) y botón de soporte.
- [14-knowledge-modal-nuevo.png](./14-knowledge-modal-nuevo.png) — Modal de creación y publicación de artículo KB.
- [32-knowledge-usuario-final.png](./32-knowledge-usuario-final.png) — Vista limpia de Base de Conocimiento para `usuario_final` (sin panel editorial de borradores).

### 6. Gestión de Accesos y Configuración del Tenant (4 Modales corregidas)
- [15-access-directorio.png](./15-access-directorio.png) — Directorio RBAC y formulario de invitación responsivo.
- [16-settings-general.png](./16-settings-general.png) — Panel completo de Configuración del Tenant.
- [17-settings-modal-servicio.png](./17-settings-modal-servicio.png) — Modal «Nuevo servicio de negocio» con padding `p-5 sm:p-6` y pie fijo.
- [18-settings-modal-sla.png](./18-settings-modal-sla.png) — Modal «Nueva política de SLA» corregida.
- [19-settings-modal-recurrencia.png](./19-settings-modal-recurrencia.png) — Modal «Nueva política de recurrencia» corregida.
- [20-settings-modal-fuente.png](./20-settings-modal-fuente.png) — Modal «Nueva fuente de eventos» corregida.

### 7. Auditoría Responsiva Móvil (`375×812`) y Sitio Público
- [21-mobile-dashboard.png](./21-mobile-dashboard.png) · [22-mobile-menu.png](./22-mobile-menu.png) · [23-mobile-events.png](./23-mobile-events.png) · [24-mobile-incidents.png](./24-mobile-incidents.png) · [25-mobile-requests-cola.png](./25-mobile-requests-cola.png) · [26-mobile-settings.png](./26-mobile-settings.png)
- [33-public-landing.png](./33-public-landing.png) · [34-public-registro.png](./34-public-registro.png)
