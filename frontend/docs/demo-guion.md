# Guion de Demostración y Validación de Build Final · Help Chair Frontend (#161)

Guion reproducible para la presentación final (Release `v1.0.0`) del **Service Desk multiempresa Help Chair**, incluyendo **Plan A** (recorrido completo desde la landing pública) y **Plan B** (contingencia si `platform/gateway` no está publicado al momento de la demo).

---

## 1. Validación del Build Final de Producción

Verificado sobre `develop` (`npm run build` → `tsc -b && vite build`):

- **Advertencias / errores de compilación:** **0**
- **División de chunks (carga diferida activa):**
  - `dist/index.html` (`0.48 kB` · gzip `0.31 kB`)
  - `dist/assets/index-*.css` (`47.26 kB` · gzip `8.58 kB`)
  - `dist/assets/PublicSite-*.js` (`47.44 kB` · gzip `13.65 kB`) — sitio público aislado
  - `dist/assets/ActivatePage-*.js` (`4.25 kB` · gzip `1.94 kB`) — activación de administrador
  - `dist/assets/App-*.js` (`289.64 kB` · gzip `65.88 kB`) — Service Desk completo
- **Contenedor de producción (`frontend/Dockerfile`):**
  - Imagen multi-stage (`node:22-alpine` → `nginx-unprivileged:1.27-alpine`, usuario no-root UID 101, puerto `8080`).
  - Sin URLs fijas en el bundle: genera `/config.json` en arranque con `BASE_DOMAIN`.
  - Endpoints de salud verificados: `GET /health/live` y `GET /health/ready` → `200 {"status":"ok"}`.
- **Pruebas unitarias y consola:** 31 archivos / 277 pruebas en verde (`vitest`), 0 `console.error` y 0 `console.warn` en producción a 1280 px y 375 px (ver [#159](https://github.com/help-chair/help-chair/issues/159)).

---

## 2. Preparación Previa a la Demo (Checklist 15 min antes)

1. Confirmar que el clúster/entorno objetivo responde:
   - Sitio público: `https://<BASE_DOMAIN>/`
   - Empresa de demostración: `https://<empresa-demo>.<BASE_DOMAIN>/`
2. Tener listas las credenciales de 3 roles en la empresa demo (sembrada con `seed_demo` en Eventos y catálogo en Peticiones/KB):
   - **Administrador** (permisos `empresa:configurar` y `usuarios:administrar`).
   - **Agente N1 / N2** (permisos `tickets:ver`, `tickets:atender`, `tickets:escalar`).
   - **Usuario final** (permiso `tickets:ver`).
3. Abrir una ventana de navegador en modo incógnito (sin extensiones que ensucien la consola) a **1280×800**, y tener listo el modo responsivo (**375 px**) para mostrar el menú móvil.
4. Tener el **video de respaldo** pregrabado a la mano en local por contingencia de red.

---

## 3. Guion de la Demostración (Duración estimada: 8–10 minutos)

### Bloque 1 · Presentación del Sitio Público (1.5 min)

- **Plan A (gateway activo):**
  1. Abrir `https://<BASE_DOMAIN>/`: mostrar portada, módulos ITIL v4, flujo en 4 pasos, sección _Quiénes somos_ y nuevo pie de página.
  2. Escribir un subdominio en **«Elige el subdominio de tu empresa»** para mostrar la validación en vivo (`Disponible`), pulsar **Comenzar registro**, mostrar `/registro`, verificación y progreso (`/estado/:id`) hasta la activación (`/activar#token=...`).
- **Plan B (si `platform/gateway` aún no está publicado en testing):**
  1. Mostrar la landing pública en `https://<BASE_DOMAIN>/` destacando que **una sola imagen** sirve el sitio público y todos los tenants según el dominio (`Host` + `/config.json`).
  2. Explicar brevemente las vistas `/registro`, `/estado/:id` y `/entrar` y saltar directamente al subdominio de la empresa ya aprovisionada (`https://<empresa-demo>.<BASE_DOMAIN>/`) para ejecutar toda la operación real en vivo.

### Bloque 2 · Operación como Administrador (2.5 min)

1. Iniciar sesión con la cuenta **Administrador** en el subdominio de la empresa (mostrar el login con el host visible y JWT RS256 en memoria).
2. Abrir **Configuración**:
   - Mostrar el **Catálogo de Servicios de Negocio** (`demo-platform-core`, `demo-collaboration`).
   - Cambiar una celda de la **Matriz de Prioridad 3×3** y mostrar el guardado inmediato.
   - Mostrar **Políticas de SLA** (tiempos de respuesta/resolución) y **Políticas de Recurrencia** (umbrales N/T para R3 y R7).
3. Abrir **Accesos**: mostrar el directorio de usuarios, departamentos, roles y el botón de invitación por correo.

### Bloque 3 · Consola de Eventos, Incidencias y Problemas como Agente (3 min)

1. Abrir **Gestión de Eventos**:
   - Mostrar los eventos reales sembrados (`seed_demo`: R1–R9), filtrar por **Excepciones** y abrir **Ver** en un evento.
   - Mostrar SLA, enrutamiento, historial de cambios y ejecutar un **triage** (`PATCH /events/{id}`) asignando responsable/nota para ver la transición automática a `Asignado`.
   - Abrir la **campana de notificaciones** en el encabezado.
2. Abrir **Incidencias**: mostrar la tabla, crear un ticket demostrando el cálculo automático de prioridad (`Impacto × Urgencia`) y escalar a Nivel 2.
3. Abrir **Problemas**: mostrar el análisis de causa raíz (5 porqués), incidencias vinculadas y errores conocidos (KEDB).

### Bloque 4 · Autoservicio como Usuario Final y Responsividad (2 min)

1. Cerrar sesión e iniciar sesión como **Usuario final** (destacar que el menú se adapta por RBAC y oculta _Operación_ y _Administración_).
2. Abrir **Base de Conocimiento**: buscar una solución publicada y mostrar el artículo.
3. Abrir **Peticiones**: levantar una solicitud desde el catálogo, mostrar el seguimiento en **Mis peticiones** y el flujo de encuesta de satisfacción.
4. Cambiar el ancho a **375 px** (DevTools) para demostrar el menú hamburguesa accesible y las tarjetas móviles sin scroll horizontal.

---

## 4. Plan de Contingencia (Video de Respaldo)

En caso de caída de red, VPN o indisponibilidad del clúster durante la presentación:

1. Reproducir el **video de respaldo** (grabado previamente siguiendo exactamente los Bloques 1–4 sobre el entorno de testing/local).
2. Mantener abierto el repositorio en GitHub para mostrar pruebas automatizadas (`vitest` / Playwright) y la guía de usuario (`frontend/docs/user-guide/README.md`).

---

## 5. Pendientes externos para cerrar `#161`

- [ ] Validación final corriendo en el dominio de producción.
- [ ] Ensayo general completo con todos los equipos.
- [ ] Grabación del video de respaldo sobre el entorno final.
