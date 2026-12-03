# Reglas de Diseño y Desarrollo para Agentes de IA · Help Chair Frontend

Cualquier agente de IA (Antigravity, OpenCode, Claude Code, Cursor) que genere, edite o refactorice código en `frontend/` DEBE cumplir estrictamente estas directrices.

---

## 🎨 1. Tokens de Diseño y Colores Semánticos

NO inventes clases de colores arbitrarias (evita `bg-purple-900`, `text-[#ff2200]`, etc.).
Usa exclusivamente las clases semánticas mapeadas en `tailwind.config.js`:

| Semántica       | Clase de Fondo                      | Clase de Texto            | Borde / Badge        | Uso ITIL v4                                  |
| --------------- | ----------------------------------- | ------------------------- | -------------------- | -------------------------------------------- |
| **Informativo** | `bg-itil-info` o `bg-blue-50`       | `text-blue-700`           | `border-blue-200`    | Eventos de sistema, backups, logins          |
| **Advertencia** | `bg-itil-warning` o `bg-amber-50`   | `text-amber-800`          | `border-amber-200`   | Umbrales de disco/CPU, pre-alertas           |
| **Excepción**   | `bg-itil-exception` o `bg-red-50`   | `text-red-700`            | `border-red-200`     | Caídas de servicio, fallos, incidentes P1/P2 |
| **Éxito / SLA** | `bg-itil-success` o `bg-emerald-50` | `text-emerald-700`        | `border-emerald-200` | Tickets resueltos, SLAs cumplidos            |
| **Petición**    | `bg-itil-request` o `bg-purple-50`  | `text-purple-700`         | `border-purple-200`  | Solicitudes estándar de catálogo             |
| **Primario**    | `bg-primary` (Indigo)               | `text-primary-foreground` | `border-border`      | Acciones principales, botones CTA            |

---

## 🧩 2. Uso Obligatorio de Componentes Base

Antes de crear elementos HTML crudos o estilos repetitivos, utiliza los componentes de `@/components/ui/`:

- **Botones:** `import { Button } from '@/components/ui/button'`
  - Variantes: `primary`, `secondary`, `outline`, `ghost`, `danger`.
  - Tamaños: `sm`, `md`, `lg`.
- **Badges / Etiquetas:** `import { Badge } from '@/components/ui/badge'`
  - Variantes ITIL: `info`, `warning`, `exception`, `success`, `request`, `default`.
- **Tarjetas:** `import { Card, CardHeader, CardTitle, CardDescription, CardContent, CardFooter } from '@/components/ui/card'`

---

## 🔤 3. Tipografía y Jerarquía

- **Fuente base:** Sistema sans-serif nativo definido en `index.css`.
- **Títulos de página/dashboard:** `text-xl font-bold text-slate-900`
- **Títulos de sección/tarjeta:** `text-base font-semibold text-slate-800`
- **Cuerpo de texto / descripciones:** `text-sm text-slate-600`
- **Metadatos, timestamps y badges:** `text-xs text-slate-600 font-medium` (evita `text-slate-400`/`text-slate-500` sobre fondo claro porque incumplen WCAG 2.1 AA `< 4.5:1`)

---

## 📐 4. Espaciado y Radios de Borde

- **Radio estándar:** `rounded-xl` para contenedores y tarjetas (`Card`), `rounded-lg` para botones y controles, `rounded-full` para badges.
- **Separación de secciones:** `space-y-6` o `gap-6`.
- **Padding interno de tarjetas:** `p-5` o `p-6`.

---

## 📚 5. Vocabulario y Convenciones ITIL v4

- **Nunca uses "tickets" de forma genérica** si puedes ser específico:
  - Si es una falla de servicio -> **Incidencia** (`Incident`).
  - Si es un pedido de catálogo/usuario -> **Petición de Servicio** (`Service Request`).
  - Si es un error recurrente o causa raíz desconocida -> **Problema** (`Problem`).
- Los eventos del monitor son **Informativo**, **Advertencia** o **Excepción**.

---

## 🌐 6. Sitio público, dominios y API

El frontend es **una sola SPA y una sola imagen** para `help-chair.com` (sitio público) y `empresaN.help-chair.com` (Service Desk). Diseño: `docs/REGISTRO-EMPRESA.md`.

- **Nunca escribas un dominio ni una URL de API en el código.** El dominio base viene de `getRuntimeConfig().baseDomain` (`src/config/runtime.ts`); la URL de una empresa se arma con `tenantUrl(subdominio)`.
- **La API se llama con rutas relativas** (`/api/public/v1/...`, `/api/<servicio>/...`) desde `src/api/`. Prohibido `fetch` con URL absoluta y prohibido leer `VITE_API_*` en el código de la app (solo las usa el proxy de `vite.config.ts`).
- **Rutas:** usa `src/lib/routing.ts` y `<Link>` de `@/components/Link`. No agregues `react-router` ni otra librería de enrutado sin acordarlo con el equipo.
  - Sitio público: se registran en `features/public/PublicSite.tsx`.
  - Service Desk: se montan desde `Root.tsx`.
- **Secretos y contraseñas:** nunca se guardan en `localStorage`/`sessionStorage`. Solo el token de seguimiento del alta vive en `sessionStorage` (`features/public/tracking.ts`).
- **Tokens de la URL** (`/verificar`, `/activar`) son de un solo uso: no los repitas en logs ni los reenvíes en una segunda llamada (cuidado con la doble ejecución de `StrictMode`, ver `VerifyPage.tsx`).
- **Estados del Alta de Empresa (`docs/REGISTRO-EMPRESA.md`):** La pantalla de progreso (`/estado/:id`) debe manejar el ciclo oficial: `pendiente_verificacion` → `aprovisionando` → `activa` (o `error` con reintento).
- **Subdominios Reservados:** El registro debe validar contra la lista negra del gateway (`www`, `api`, `admin`, `app`, `mail`, `status`, `help`, `support`).
- **Autenticación en Memoria (D-24):** El JWT vive únicamente en el estado en memoria de React (`api/access.ts`); nunca se persiste en `localStorage`.
- **Accesibilidad:** las páginas públicas también deben cumplir WCAG 2.1 AA (etiquetas, `role="alert"`/`aria-live` para mensajes, foco visible).

---

## 🏛️ 7. Arquitectura Modular del Service Desk (`src/features/`)

El Service Desk sigue una **Feature-Driven Architecture** organizada estrictamente por prácticas ITIL v4:

```text
src/features/
├── public/     # 🌐 Portal público: Landing, Registro de empresa y Status
├── dashboard/  # 📊 Dashboard Central: Gateway del Service Desk y KPIs globales
├── events/     # ⚡ Equipo 1: Gestión de Eventos y Monitoreo en tiempo real
├── access/     # 🔐 Equipo 2: Gestión de Accesos, login de stack y usuarios/roles
├── requests/   # 📥 Equipo 3: Gestión de Peticiones, catálogo y solicitudes
├── incidents/  # 🚨 Equipo 4: Gestión de Incidencias, Kanban y matriz de prioridad
├── problems/   # 🛡️ Equipo 5: Gestión de Problemas, causa raíz y KEDB
└── knowledge/  # 📚 Equipo 5: Base de Conocimiento y autoservicio
```

### Reglas de Desarrollo de Módulos para Agentes:
1. **Cascarón Común Inmutable (`src/components/layout/ServiceDeskLayout.tsx`):**
   - El Sidebar, Header superior, badges del tenant y notificaciones viven en `ServiceDeskLayout`.
   - **PROHIBIDO** reescribir o duplicar el Sidebar o Header dentro de las páginas de cada módulo.
   - **Responsivo (#157):** desde `lg` (1024 px) el Sidebar es fijo; debajo, se oculta y se abre con la hamburguesa del Header como panel (`role="dialog"`, `Escape`, `inert` en el contenido). Tu página no tiene que hacer nada para el menú, pero sí debe caber sin scroll horizontal a **375, 768 y 1280 px**. Si necesitas cambiar la estructura según el ancho (por ejemplo, tabla → tarjetas), usa `useMediaQuery(ESCRITORIO)` de `@/lib/useMediaQuery`; para lo demás bastan las clases responsivas de Tailwind. Referencia: `frontend/docs/incidents/README.md` §3.
   - Tu módulo debe exportar un componente principal autónomo (ej. `export function IncidentsPage()`).
2. **Conexión en `src/App.tsx`:**
   - Para registrar o activar un módulo, se añade su clave al tipo `TabKey` en `ServiceDeskLayout.tsx` y se monta condicionalmente en `src/App.tsx`.
3. **Formularios e Inputs:**
   - Todo formulario debe usar los componentes estandarizados de `@/components/ui/form` (`Field`, `Input`, `Select`, `Textarea`), que ya cuentan con los estados visuales *Default*, *Focus*, *Error*, y accesibilidad WCAG (`aria-invalid`, `aria-describedby`).
4. **Mocks y Contratos:**
   - Mientras el microservicio backend publica su API oficial en `contracts/<servicio>/openapi.yaml`, define los datos simulados en un archivo local `data.ts` dentro de tu carpeta `features/<servicio>/`. Cuando el contrato exista, genera los tipos en `types.ts` a partir del OpenAPI.

---

## 📸 8. Evidencias de Diseño y Capturas de Figma (`frontend/docs/`)

Para mantener el orden del monorepo y evitar conflictos entre sistemas operativos (Linux y Windows):

- **Ubicación obligatoria:** Las capturas de pantalla, flujos exportados y evidencias de diseño en Figma deben guardarse exclusivamente dentro de `frontend/docs/<practica>/`:
  ```text
  frontend/docs/
  ├── access/       # Capturas del módulo de Accesos (Equipo 2)
  ├── dashboard/    # Capturas del Dashboard central / Home
  ├── events/       # Capturas del Monitor de Gestión de Eventos (Equipo 1)
  ├── incidents/    # Capturas de la Gestión de Incidencias (Equipo 4)
  ├── knowledge/    # Capturas de la Base de Conocimiento (Equipo 5)
  ├── problems/     # Capturas de la Gestión de Problemas (Equipo 5)
  ├── public/       # Capturas del Portal Público / Landing / Registro
  └── requests/     # Capturas de la Gestión de Peticiones (Equipo 3)
  ```
- **Convención de nombres de archivo:**
  - Nombres estrictamente en **minúsculas** en formato kebab-case (ejemplo: `dashboard-incidentes.png`, `modal-nuevo-ticket.png`).
  - **PROHIBIDO** usar espacios, mayúsculas, tildes o caracteres especiales (evita rutas como `Diseño/`, `Captura 1.png` o caracteres ilegales en Windows/Git como `<` o `>`).
  - Esta carpeta es **únicamente para evidencias gráficas y documentación complementaria**. Queda terminantemente **PROHIBIDO** colocar proyectos de Vite, archivos `package.json` o código ejecutable dentro de `frontend/docs/`.

---

## ♿ 9. Calidad, Accesibilidad y Microcopy

Todo desarrollo en el frontend debe apegarse a los estándares de experiencia y accesibilidad detallados en la skill `help-chair-design` (`frontend/.agents/skills/help-chair-design/SKILL.md`):

1. **Microcopy Orientado a la Acción:**
   - Botones con verbos explícitos y en voz activa (`Guardar Cambios`, `Crear Petición`, `Escalar a Nivel 2`), nunca textos genéricos como `Enviar` o `Aceptar`.
   - Coherencia total entre la acción y el mensaje de confirmación/toast.
2. **Tratamiento Obligatorio de Estados:**
   - Todo componente o tabla con datos asíncronos debe manejar sus 3 estados: **Carga** (`Skeleton`/spinner), **Vacío** (`Empty State` con llamada a la acción) y **Error** (explicativo y con botón de reintento).
3. **Estándares de Accesibilidad (WCAG 2.1 AA):**
   - Identificadores accesibles en formularios con `useId()` de React.
   - Contraste mínimo `4.5:1`: usa `text-slate-600` (en lugar de `text-slate-400`/`500`) sobre fondos claros (`bg-white`, `bg-slate-50`) y evita `opacity-75` en botones de color.
   - Navegación 100% operable por teclado con `focus-visible:ring-2` y `aria-pressed` en filtros tipo tarjeta.
   - Modales con `role="dialog"`, `aria-modal="true"`, cierre con `Escape`, **trampa de foco (`Tab`/`Shift+Tab`)** y **restauración de foco** al cerrar (o usar `@/components/ui/modal`).
   - Tablas con `scope="col"` en `<th>`, `aria-label` en `<table>`, `aria-label` descriptivo en botones repetidos por fila (ej. `"Ver detalle de <título>"`) y scroll horizontal responsivo (`overflow-x-auto` y `min-w-[640px]`).
   - Íconos decorativos junto a texto con `aria-hidden="true"`, estados de carga con `role="status"` y contadores dinámicos con `aria-live="polite"`.

---

## 🔄 10. Sincronización Quirúrgica de Contratos (`contracts/`)

Para asegurar la coherencia entre el frontend y los backends sin desperdiciar tokens ni ralentizar respuestas:

1. **Lectura Quirúrgica Bajo Demanda:**
   - Al implementar o modificar vistas, formularios o tipos de un módulo (`src/features/<modulo>/`), el agente **DEBE consultar únicamente el archivo `contracts/<modulo>/openapi.yaml` correspondiente**.
   - **PROHIBIDO** escanear todo `/services/` o contratos de otros equipos de forma preventiva para no saturar el contexto.
2. **Validación de Paridad (Tipos y Campos):**
   - Verifica que los nombres de propiedades en `src/features/<modulo>/types.ts` coincidan exactamente con los esquemas del contrato OpenAPI (evita inventar campos como `status_id` si el contrato espera `status`).
3. **Mapeo de Responsabilidades (`.github/CODEOWNERS`):**
   - `contracts/events/` ↔ `@Alexis-sillyprogrammer` / `@DonitaCosmica` (Equipo 1: Eventos)
   - `contracts/access/` ↔ `@JohanPEBO` / `@spartan117alan1` (Equipo 2: Accesos)
   - `contracts/requests/` ↔ `@Zteven` / `@ivan0407mv` (Equipo 3: Peticiones)
   - `contracts/incidents/` ↔ `@DiegoMH890` / `@decko67` (Equipo 4: Incidencias)
   - `contracts/problems/` y `contracts/knowledge/` ↔ `@Leon2411` / `@PabloH126` (Equipo 5: Problemas y KB)
   - `contracts/gateway/` ↔ `@DonitaCosmica` / `@decko67` (Equipo 7: Plataforma)
   - `frontend/` ↔ `@ALLexelsus7` / `@DiegoMH890` (Equipo 6: Frontend)

---

## 🗂️ 11. Kanban y cierre de issues

Al terminar un issue del Kanban Frontend o una implementación nueva:

1. Si el issue ya está en el tablero **Kanban - Frontend**, **pregunta al desarrollador** si desea moverlo a `In progress`, `In review` o `Done` según el estado.
2. Si no está en el tablero, pregunta si desea **agregarlo/crearlo** y con qué etiquetas (`fase N`, área).
3. **Nunca** muevas ni crees tarjetas sin confirmación.
4. Regla de estado:
   - Implementación en curso → `In progress`
   - PR abierto → `In review`
   - PR fusionado y validado → `Done`
5. Al crear o mover un issue, **propón** (y confirma antes de fijarlos):
   - **Priority** (`Alta` / `Media` / `Baja`), como campo del tablero y como etiqueta `prioridad: alta|media|baja`.
   - **Size** (`XS`–`XL`) y **Estimate** (puntos).
   - Criterio orientativo: `bug`/`infra` → Alta, `docs` → Baja, el resto → Media.

Ayuda opcional: `node scripts/kanban.mjs <numero-de-issue>` imprime el estado actual del issue en el tablero y el comando `gh` exacto para moverlo (requiere `gh` autenticado).

---

## ✅ 12. Verificación obligatoria antes de abrir PR (CI)

El workflow de publicación (`publish-images.yml` / `Makefile: lint`) falla si el código no cumple el formato de Prettier. Antes de hacer `commit`/`push` o abrir un PR en `frontend/`, ejecuta siempre:

```bash
cd frontend
npm run format:check   # o: npx prettier --check <archivos-modificados>
npm run lint
npm run typecheck
npm run test -- --run
npm run build
```

Si `format:check` reporta diferencias, ejecuta `npm run format` (o `npx prettier --write <archivos>`) antes de subir tus cambios.




