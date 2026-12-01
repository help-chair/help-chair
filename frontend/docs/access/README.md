# Módulo de Gestión de Accesos (Frontend)

Documentación técnica y funcional de las vistas de **Gestión de Accesos** en el Service Desk de Help Chair (Equipo 2 · ITIL v4 *Access Management*).

---

## 1. Descripción funcional de las vistas

El módulo cubre tres momentos distintos de la vida de una cuenta: entrar al Service Desk, activarla por primera vez y administrarla.

### 1.1 Inicio de sesión ([`LoginPage`](../../src/features/access/LoginPage.tsx))

Es la puerta del Service Desk: mientras no hay sesión, `App.tsx` no monta ninguna otra pantalla.

1. **Formulario de acceso:** correo y contraseña (`POST /login`). Al responder, el token de acceso y el de refresco se guardan **solo en memoria** (D-24, nunca en `localStorage`) y la sesión sube a `App.tsx`.
2. **Cuenta bloqueada:** si Accesos responde `423 cuenta_bloqueada`, la pantalla deshabilita el formulario y explica que un administrador tiene que reactivarla; no deja seguir intentando.
3. **Credenciales inválidas, servicio caído y validación:** cada caso tiene su mensaje con `role="alert"`, y el correo se valida antes de llamar a la API.
4. **Contexto del tenant:** muestra a qué subdominio se está entrando, armado con `tenantUrl()`; el dominio nunca está escrito en el código.

### 1.2 Activación de la cuenta ([`ActivatePage`](../../src/features/desk/ActivatePage.tsx))

Ruta pública `/activar?token=…`. Toma el token de un solo uso del correo de invitación y pide la contraseña nueva (mínimo 12 caracteres, según el contrato) con `POST /activate`. El token no se reenvía en una segunda llamada, con cuidado de la doble ejecución de `StrictMode`.

### 1.3 Asistente de configuración inicial ([`OnboardingWizard`](../../src/features/access/OnboardingWizard.tsx))

Se abre una sola vez, en lugar del Service Desk, cuando el usuario de la sesión tiene `empresa:configurar` y su `onboarding_completed` viene en `false`. Son tres pasos:

1. **Departamentos:** lista los que ya existen (`GET /departamentos`) y permite crearlos (`POST /departamentos`), rechazando nombres repetidos antes de llamar a la API.
2. **Usuarios:** invita al primer equipo (`POST /usuarios`) con nombre, correo, rol del catálogo (`GET /roles`) y departamento. Cada invitación se agrega a la lista del paso sin recargar.
3. **Confirmación:** resume lo configurado y cierra el asistente con `PATCH /me/onboarding`.

El botón **Configurar después** deja entrar al Service Desk sin marcar el onboarding: si algún endpoint falla, el administrador no se queda encerrado en el asistente.

### 1.4 Gestión de usuarios y roles ([`UsersPage`](../../src/features/access/UsersPage.tsx))

Es la pestaña **Accesos** de la barra lateral, visible solo con el permiso `usuarios:administrar`.

1. **Directorio desde el backend, sin datos ficticios:** carga usuarios, catálogo de roles y departamentos (`GET /usuarios`, `GET /roles`, `GET /departamentos`). Si Accesos no responde, muestra el error; si responde `403`, explica que el rol no puede consultar el directorio.
2. **Buscar y filtrar:** el texto y el filtro de rol se mandan como parámetros a `GET /usuarios` (con 250 ms de espera entre teclas), no se filtran en el navegador.
3. **Tabla:** nombre, correo, rol, departamento, estado de la cuenta (*Activa*, *Invitación pendiente*, *Bloqueada*, *Suspendida*) y último acceso.
4. **Cambiar rol y departamento:** los dos son selectores en la propia fila y guardan con `PATCH /usuarios/{id}`. El departamento se puede dejar en *Sin asignar* (manda `null`).
5. **Invitar a un usuario:** nombre, correo, rol y departamento (`POST /usuarios`). La cuenta se crea sin contraseña y el enlace de activación va por correo; si el correo ya existe, el servicio responde `409` y la pantalla lo avisa.
6. **Desbloquear una cuenta:** `POST /usuarios/{id}/desbloquear` levanta el bloqueo por intentos fallidos y reinicia el contador.

### Capturas de pantalla (vista local contra `services/access`)

**Inicio de sesión en el subdominio de la empresa:**

![Pantalla de inicio de sesión con el subdominio de la empresa](./login-subdominio.png)

**Asistente, paso 1 · Departamentos:**

![Paso de departamentos del asistente de configuración inicial](./asistente-departamentos.png)

**Asistente, paso 2 · Usuarios:**

![Paso de invitación de usuarios del asistente](./asistente-usuarios.png)

**Asistente, paso 3 · Confirmación:**

![Paso de confirmación del asistente](./asistente-confirmacion.png)

**Directorio de usuarios, con el formulario de invitación y la tabla de cuentas:**

![Formulario de invitación y tabla de usuarios con selectores de rol y departamento](./usuarios-directorio.png)

---

## 2. Arquitectura y archivos relacionados

| Archivo | Responsabilidad |
| --- | --- |
| [`src/features/access/LoginPage.tsx`](../../src/features/access/LoginPage.tsx) | Pantalla de inicio de sesión: valida, llama a `login`, guarda los tokens en memoria y entrega la sesión. |
| [`src/features/access/OnboardingWizard.tsx`](../../src/features/access/OnboardingWizard.tsx) | Asistente de 3 pasos: departamentos, invitaciones y cierre del onboarding. |
| [`src/features/access/UsersPage.tsx`](../../src/features/access/UsersPage.tsx) | Directorio de usuarios: búsqueda, filtros, cambio de rol y departamento, invitaciones y desbloqueo. |
| [`src/features/access/navegacion.ts`](../../src/features/access/navegacion.ts) | `seccionesVisibles()` y `seccionInicial()`: qué pestañas ve cada rol según sus permisos. Lo usan la barra lateral y el Dashboard. |
| [`src/features/access/roles.ts`](../../src/features/access/roles.ts) | `NOMBRE_ROL`: nombres para mostrar mientras carga `GET /roles`. El catálogo de la API manda. |
| [`src/features/access/types.ts`](../../src/features/access/types.ts) | Tipos con los mismos nombres de campo que el contrato (`Sesion`, `Usuario`, `UsuarioActual`, `Rol`, `Departamento`, `Permiso`). |
| [`src/features/desk/ActivatePage.tsx`](../../src/features/desk/ActivatePage.tsx) | Ruta pública `/activar`: consume el token de un solo uso y fija la contraseña. |
| [`src/api/access.ts`](../../src/api/access.ts) | Cliente HTTP tipado según `contracts/access/openapi.yaml` y almacén en memoria de los tokens (`setAccessToken`, `getRefreshToken`). |
| [`src/api/client.ts`](../../src/api/client.ts) | `apiGet`/`apiPost`/`apiPatch`, `ApiError`, `mensajeDeError` y el refresco automático del token: una sola promesa compartida y un único reintento. |
| [`src/App.tsx`](../../src/App.tsx) | Monta `LoginPage` sin sesión, el asistente cuando falta configurar la empresa, y `UsersPage` cuando `tabActual === 'access'`. También cierra sesión con `POST /logout`. |
| [`src/Root.tsx`](../../src/Root.tsx) | Enruta `/activar` antes de que exista una sesión. |
| Pruebas (Vitest) | [`LoginPage.test.tsx`](../../src/features/access/LoginPage.test.tsx) · [`OnboardingWizard.test.tsx`](../../src/features/access/OnboardingWizard.test.tsx) · [`UsersPage.test.tsx`](../../src/features/access/UsersPage.test.tsx) · [`navegacion.test.ts`](../../src/features/access/navegacion.test.ts) |

Este módulo no tiene `data.ts`: desde la Fase 3 no hay datos simulados de respaldo y todas las pantallas hablan con la API real.

### Roles y permisos

El contrato define cuatro roles y cinco permisos. `navegacion.ts` los traduce a pestañas, y el Dashboard usa las mismas reglas para no mostrar atajos a secciones que el rol no puede abrir.

| Permiso | Secciones que habilita |
| --- | --- |
| `tickets:ver` | Dashboard, Peticiones y Base de Conocimiento (visibles para todos los roles) |
| `tickets:atender` | Eventos e Incidencias |
| `tickets:escalar` | Problemas |
| `usuarios:administrar` | Accesos |
| `empresa:configurar` | Abre el asistente de configuración inicial |

---

## 3. Conexión con el backend (`services/access`)

- **Contrato OpenAPI:** [`contracts/access/openapi.yaml`](../../../contracts/access/openapi.yaml) (propiedad de `@JohanPEBO` / `@spartan117alan1`).
- **Ruta base:** `/api/access/v1`. En desarrollo, Vite manda `/api/access` a `VITE_API_ACCESS_URL` (por omisión `http://localhost:8002`, ver [`frontend/.env.example`](../../.env.example)). Nunca se escribe una URL absoluta en el código de la app.
- **Autenticación:** el token de acceso se firma con RS256 y vive **solo en memoria** (D-24). `client.ts` lo agrega como `Authorization: Bearer <JWT>` en cada petición y, ante un `401`, refresca una sola vez con `POST /refresh` y reintenta la llamada original; si el refresco falla, limpia los dos tokens y la UI vuelve al login. Un recargado del navegador pierde la sesión a propósito.
- **Forma de las respuestas:** las listas vienen envueltas en `{ "resultados": [...] }` y los errores en `{ "codigo", "detalle", "campos?" }`, que es justo lo que lee `mensajeDeError()`.

### Estado de integración

| Endpoint | Función cliente | Integrado en UI |
|---|---|---|
| `POST /login` | `login()` | ✅ `LoginPage` (incluye el 423 de cuenta bloqueada) |
| `POST /refresh` | `refreshSession()` | ✅ Automático en `client.ts` ante un 401 |
| `POST /logout` | `logout()` | ✅ Botón de cerrar sesión en `App.tsx` |
| `POST /activate` | `activateAccount()` | ✅ `ActivatePage` (`/activar`) |
| `PATCH /me/onboarding` | `completeOnboarding()` | ✅ Último paso del asistente |
| `GET /usuarios` | `listUsers()` | ✅ Directorio, con `buscar` y `rol` como parámetros |
| `POST /usuarios` | `inviteUser()` | ✅ Invitar desde el directorio y desde el asistente (409 si el correo existe) |
| `PATCH /usuarios/{id}` | `updateUser()` | ✅ Cambio de rol y de departamento en la fila |
| `POST /usuarios/{id}/desbloquear` | `unlockUser()` | ✅ Botón de desbloqueo |
| `GET /roles` | `listRoles()` | ✅ Catálogo del directorio y del asistente |
| `GET /departamentos` | `listDepartments()` | ✅ Selectores del directorio y lista del asistente |
| `POST /departamentos` | `createDepartment()` | ✅ Paso 1 del asistente |
| `GET /me` | `getCurrentUser()` | 🔧 No hace falta: `POST /login` ya devuelve al usuario con sus permisos |
| `GET /usuarios/{id}` | — | 🔧 No hace falta: la tabla usa los datos de la lista |
| `GET /.well-known/jwks.json` | — | 🔧 No es del frontend: la consumen los otros microservicios para validar el JWT |
| `POST /internal/v1/bootstrap-admin` | — | 🔧 No es del frontend: es interna, para crear al administrador inicial de una empresa |

### Datos que el contrato no tiene

- **Catálogo de servicios y SLAs:** el asistente no los configura porque el contrato de Eventos no los expone en la v1; está anotado en el propio `OnboardingWizard.tsx`.
- **Suspender o reactivar una cuenta a mano:** `PATCH /usuarios/{id}` acepta `estado`, pero todavía no hay acción en la UI; hoy el estado solo cambia por activación o por bloqueo.
- **Historial de accesos:** el contrato solo guarda `ultimo_acceso`, no la bitácora de sesiones.

---

## 4. Cómo probar localmente

Desde la carpeta `frontend/`:

```bash
# Pruebas del módulo de Accesos
npm run test -- src/features/access

# Servidor de desarrollo
npm run dev
```

Para ver datos reales en `http://localhost:5173/?site=desk` hace falta `services/access` corriendo en el puerto 8002 con su base de datos. Desde la raíz del repo:

```bash
cd services/access
make migrate
make seed
make run
```

Las capturas se tomaron así. El administrador inicial se crea con `POST /internal/v1/bootstrap-admin`, que devuelve el token de activación para abrir `/activar?token=…` y fijar la contraseña; el detalle del flujo completo está en el README de `services/access`.
