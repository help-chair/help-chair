# Módulo de Gestión de Problemas (Frontend)

Documentación técnica y funcional de la vista de **Gestión de Problemas** en el Service Desk de Help Chair (Equipo 5 · ITIL v4 *Problem Management*).

## Autorización #255

La [matriz adoptada](https://github.com/help-chair/help-chair/blob/e004bfc/contracts/knowledge/authorization.md)
combina rol, permiso y responsabilidad. El menú conserva `tickets:escalar`.
N1 registra sin responsable y vincula; N2 puede tomar un problema libre con un
PATCH exclusivo a su ID y gestiona los propios. El administrador asigna mediante
un ID real con `empresa:configurar`; no hay un catálogo ficticio de responsables.
Crear y vincular requieren `tickets:escalar`, las acciones técnicas `tickets:atender`.
Los controles y formularios reflejan estas reglas; el backend autoriza cada llamada.

La renovación propaga la sesión completa a React. Cambiar identidad, rol o permisos
remonta Problems y KB para descartar formularios y datos anteriores. Un 401 o refresco
tardío de otra sesión no puede restaurarla, borrar la nueva ni reenviar su acción.
El alta de error conocido tampoco continúa con el cambio de estado tras desmontar
la vista. Tokens permanecen en memoria. KB conserva su interfaz de lectura existente;
sus resultados ya llegan filtrados por la autorización del servidor.

Esta contribución complementa [Problems #478](https://github.com/help-chair/help-chair/pull/478)
y [Knowledge #479](https://github.com/help-chair/help-chair/pull/479); requiere integrar
esas políticas para el recorrido funcional. Las capturas siguientes documentan el
diseño anterior y no acreditan qué acciones tiene habilitadas cada rol actualmente.

---

## 1. Descripción funcional de la vista

La pantalla [`ProblemsPage`](../../src/features/problems/ProblemsPage.tsx) sirve para encontrar la causa raíz de las incidencias que se repiten y para publicar soluciones temporales (errores conocidos) mientras se corrige el fondo del problema. Al entrar a **Problemas** desde la barra lateral:

1. **Carga desde el backend, sin datos ficticios:** lee **todas las páginas** de problemas y de errores conocidos (`page_size=100`) y los incidentes vinculados a cada problema. Si `services/problems` no responde, muestra el error y el botón **Reintentar**.
2. **Indicadores:** problemas abiertos (y cuántos son de prioridad crítica), detectados por patrón, errores conocidos activos e incidencias vinculadas.
3. **Tabla de problemas registrados:** código `PRB-xxx`, título y descripción, origen (*Patrón detectado* o *Manual*), prioridad, estado, número de incidencias y asignación. Los filtros **Estado**, **Prioridad** y **Origen** se aplican sobre los problemas ya cargados.
4. **Registrar problema:** formulario con título, descripción, prioridad y asignación (`POST /problemas/`). El servicio lo crea en estado `registrado`.
5. **Detalle del problema (Ver análisis):**
   - Ciclo de vida: `registrado → en_analisis → causa_identificada → error_conocido → resuelto → cerrado`. El botón principal solo avanza al siguiente estado (`POST /problemas/{id}/estado/`).
   - Para pasar a `causa_identificada` pide la **causa raíz**. Al pasar a `error_conocido` pide la **solución temporal** y publica el error conocido (`POST /errores-conocidos/`).
   - Incidencias vinculadas: **Vincular incidencia** (`POST /problemas/{id}/incidentes/`; si ya estaba vinculada, el servicio responde 409 y la pantalla lo avisa) y **Desvincular** (`DELETE …/incidentes/{incidente_id}/`).
   - Tarjeta del error conocido con su solución temporal y los datos del problema.
6. **Base de errores conocidos (KEDB):** tarjetas con la causa raíz y la solución temporal; las retiradas (`activo=false`) se muestran como *Ya no se necesita*.

### Capturas de pantalla (vista local contra `services/problems`)

**Lista con indicadores, tabla y KEDB:**

![Lista de problemas con indicadores y base de errores conocidos](./problemas-lista.png)

**Filtro por origen *Patrón detectado*:**

![Filtro por origen en la tabla de problemas](./problemas-filtro-patron.png)

**Detalle de un problema en `error_conocido`:**

![Detalle de PRB-003 con ciclo de vida, causa raíz, error conocido e incidencias vinculadas](./problemas-detalle.png)

**Vincular una incidencia:**

![Formulario para vincular una incidencia a un problema](./problemas-vincular-incidencia.png)

**Registrar un problema:**

![Formulario para registrar un problema](./problemas-registrar.png)

**Estado de error cuando el servicio no responde:**

![Estado de error con botón Reintentar](./problemas-error.png)

---

## 2. Arquitectura y archivos relacionados

| Archivo | Responsabilidad |
| --- | --- |
| [`src/features/problems/ProblemsPage.tsx`](../../src/features/problems/ProblemsPage.tsx) | Componente principal: cambia entre lista y detalle, abre los formularios y muestra avisos, carga y error. |
| [`src/features/problems/ProblemMetrics.tsx`](../../src/features/problems/ProblemMetrics.tsx) | Las 4 tarjetas de indicadores. |
| [`src/features/problems/ProblemTable.tsx`](../../src/features/problems/ProblemTable.tsx) | Tabla de problemas con los filtros de estado, prioridad y origen. |
| [`src/features/problems/ProblemDetail.tsx`](../../src/features/problems/ProblemDetail.tsx) | Detalle: encabezado, ciclo de vida, causa raíz, incidencias vinculadas, error conocido y datos. |
| [`src/features/problems/ProblemLifecycle.tsx`](../../src/features/problems/ProblemLifecycle.tsx) | Indicador de pasos del ciclo de vida. |
| [`src/features/problems/ProblemModals.tsx`](../../src/features/problems/ProblemModals.tsx) | Formularios: registrar problema, vincular incidencia, causa raíz y publicar error conocido. |
| [`src/features/problems/KnownErrorList.tsx`](../../src/features/problems/KnownErrorList.tsx) | Tarjetas de la base de errores conocidos (KEDB). |
| [`src/features/problems/ProblemBadges.tsx`](../../src/features/problems/ProblemBadges.tsx) | Insignias de estado, prioridad y origen. |
| [`src/features/problems/useProblemas.ts`](../../src/features/problems/useProblemas.ts) | Estado del módulo y acciones (registrar, cambiar estado, vincular, desvincular, publicar error conocido) contra la API. |
| [`src/features/problems/api.ts`](../../src/features/problems/api.ts) | `cargarProblemas`: lee todas las páginas de problemas y errores conocidos y los vínculos de cada problema. |
| [`src/features/problems/data.ts`](../../src/features/problems/data.ts) | Catálogos de presentación (estados, prioridades, orígenes, textos de cada avance) y utilidades (`codigoProblema`, `codigoError`, `formatFecha`). |
| [`src/features/problems/types.ts`](../../src/features/problems/types.ts) | Tipos con los mismos nombres de campo que el contrato. |
| [`src/api/problems.ts`](../../src/api/problems.ts) | Cliente HTTP tipado según `contracts/problems/openapi.yaml`. |
| [`src/api/paginacion.ts`](../../src/api/paginacion.ts) | `leerTodasLasPaginas`: recorre `page`/`page_size` hasta que no haya `next` (compartido con Base de Conocimiento). |
| [`src/api/problems.test.ts`](../../src/api/problems.test.ts) · [`src/features/problems/ProblemsPage.test.tsx`](../../src/features/problems/ProblemsPage.test.tsx) | Pruebas (Vitest) del cliente y de la pantalla. |
| [`src/features/access/navegacion.ts`](../../src/features/access/navegacion.ts) | La pestaña `problems` requiere el permiso `tickets:escalar` (administrador, agente N1 y N2). |
| [`src/App.tsx`](../../src/App.tsx) | Renderiza `<ProblemsPage />` cuando `tabActual === 'problems'`. |

---

## 3. Conexión con el backend (`services/problems`)

- **Contrato OpenAPI:** [`contracts/problems/openapi.yaml`](../../../contracts/problems/openapi.yaml).
- **Ruta base:** `/api/problems/v1`. En desarrollo, Vite manda `/api/problems` a `VITE_API_PROBLEMS_URL` (por omisión `http://localhost:8005`, ver [`frontend/.env.example`](../../.env.example)).
- **Autenticación:** el cliente añade `Authorization: Bearer <JWT>` de la sesión de Accesos en cada petición. El servicio todavía no valida el token (pendiente de Fase 3 en `services/problems/config/settings.py`).
- **Paginación:** `page` (desde 1) y `page_size` (máximo 100). El cliente avanza por número de página y no sigue la URL de `next`, porque el backend la arma con su propio host.

### Estado de integración

| Endpoint | Función cliente | Integrado en UI |
|---|---|---|
| `GET /problemas/` | `listarProblemas()` | ✅ Lista, indicadores y detalle (todas las páginas) |
| `POST /problemas/` | `crearProblema()` | ✅ Registrar problema |
| `POST /problemas/{id}/estado/` | `cambiarEstadoProblema()` | ✅ Botón de avance del ciclo de vida, con causa raíz |
| `GET /problemas/{id}/incidentes/` | `listarIncidentesDeProblema()` | ✅ Incidencias vinculadas |
| `POST /problemas/{id}/incidentes/` | `vincularIncidenteProblema()` | ✅ Vincular incidencia (409 si ya estaba) |
| `DELETE /problemas/{id}/incidentes/{incidente_id}/` | `desvincularIncidenteProblema()` | ✅ Desvincular |
| `GET /errores-conocidos/` | `listarErroresConocidos()` | ✅ KEDB y tarjeta del detalle (todas las páginas) |
| `POST /errores-conocidos/` | `crearErrorConocido()` | ✅ Publicar error conocido |
| `GET /problemas/{id}/` | — | 🔧 No hace falta: el detalle usa los datos de la lista |
| `PATCH /problemas/{id}/` | — | 🔧 Pendiente: editar prioridad, asignación o descripción |
| `GET /errores-conocidos/{id}/` | — | 🔧 No hace falta: la KEDB usa los datos de la lista |
| `PATCH /errores-conocidos/{id}/` | — | 🔧 Pendiente: retirar un error conocido o enlazar su artículo de KB |

### Datos que el contrato no tiene

- **Análisis de 5 porqués:** el contrato solo guarda la conclusión en `causa_raiz`. La sección del detalle indica que todavía no hay análisis y muestra la causa raíz.
- **Descripción de cada incidencia:** el contrato solo guarda el ID (`incidente_id`); el detalle de cada una está en el módulo de Incidencias.
- **Analistas para asignar:** la lista de *Asignar a* es fija (`ANALISTAS` en `data.ts`) hasta que Accesos exponga a los agentes para quien no administra usuarios.

---

## 4. Cómo probar localmente

Desde la carpeta `frontend/`:

```bash
# Pruebas del módulo de Problemas
npm run test -- src/api/problems.test.ts src/api/paginacion.test.ts src/features/problems

# Servidor de desarrollo
npm run dev
```

Para ver datos reales en `http://localhost:5173/?site=desk` hacen falta `services/access` (puerto 8002, para iniciar sesión con un rol que tenga `tickets:escalar`) y `services/problems` (puerto 8005) con su base PostgreSQL. Cómo levantarlos está en el README de cada servicio. Las capturas se tomaron así, con problemas creados desde la propia API.

## Adaptación propia a tickets:resolver — #255

Las guardas aportadas por Pablo en PR482 consumen los permisos firmados de Accesos
y la [matriz del módulo](../../../contracts/knowledge/authorization.md). Resolver
separa las capacidades técnicas; el rol se conserva para mostrar/auditar, sin
autorizar por su nombre. Gestionar exige atender + resolver y responsabilidad
propia, salvo empresa:configurar; asignar no concede por sí solo gestión técnica.
La autoasignación en el alta exige resolver; tomar requiere problema libre y PATCH
exclusivo. Crear y vincular siguen exigiendo escalar.

El adaptador local admite la lista de permisos actual sin modificar tipos globales
de Accesos, sesión, navegación o layouts. El backend sigue siendo la autoridad y
puede denegar acciones aunque la interfaz las muestre. La actualización de la
matriz se propone en PR538 y los consumidores en PR536/537, pendientes de integrar.
