# Módulo de Base de Conocimiento (Frontend)

Documentación técnica y funcional de la vista de **Base de Conocimiento** en el Service Desk de Help Chair (Equipo 5 · ITIL v4 *Knowledge Management*).

---

## 1. Descripción funcional de la vista

La pantalla [`KnowledgePage`](../../src/features/knowledge/KnowledgePage.tsx) reúne las soluciones paso a paso del Service Desk. Al entrar a **Base de Conocimiento** desde la barra lateral:

1. **Carga desde el backend, sin datos ficticios:** lee **todas las páginas** de artículos (`page_size=100`) que el servicio deja ver. Si `services/knowledge` no responde, muestra el error y el botón **Reintentar**.
2. **Buscador:** busca las palabras en el título, el resumen, la categoría y los pasos de los artículos cargados, sin importar acentos ni guiones (`contrasena` encuentra *contraseña* y `wifi` encuentra *Wi-Fi*). Primero muestra los que coinciden en el título o el resumen.
3. **Filtro por categoría:** las etiquetas salen de las categorías que traen los artículos, con su total. Las categorías son dinámicas en el servicio: las conocidas tienen nombre legible y las nuevas se muestran con su código.
4. **Lista de artículos:** título, resumen, categoría, audiencia (*Empresa* o *Solo soporte*), fecha de actualización y, si no está publicado, su estado (*Borrador* o *Archivado*).
5. **Estado de los artículos:** cuenta publicados, borradores y archivados y sirve para filtrar la lista por estado.
6. **Borradores por revisar:** lista los borradores, que todavía no ven los usuarios de la empresa.
7. **Lector del artículo:** resumen, pasos numerados, qué hacer si sigue sin funcionar y artículos relacionados (publicados de la misma categoría).

### Capturas de pantalla (vista local contra `services/knowledge`)

**Lista de artículos con categorías, estados y borradores por revisar:**

![Base de Conocimiento con la lista de artículos](./conocimiento-buscador.png)

**Búsqueda en lenguaje natural:**

![Resultados de la búsqueda «no tengo wifi en el edificio B»](./conocimiento-busqueda.png)

**Filtro por estado *Borradores*:**

![Lista filtrada por borradores](./conocimiento-borradores.png)

**Lector de un artículo:**

![Lector del artículo «Cómo reconectarte al Wi-Fi del edificio B»](./conocimiento-articulo.png)

**Estado de error cuando el servicio no responde:**

![Estado de error con botón Reintentar](./conocimiento-error.png)

---

## 2. Arquitectura y archivos relacionados

| Archivo | Responsabilidad |
| --- | --- |
| [`src/features/knowledge/KnowledgePage.tsx`](../../src/features/knowledge/KnowledgePage.tsx) | Componente principal: buscador, filtros por categoría y estado, lista, borradores por revisar, carga y error. |
| [`src/features/knowledge/ArticleList.tsx`](../../src/features/knowledge/ArticleList.tsx) | Tarjetas de artículos. |
| [`src/features/knowledge/ArticleView.tsx`](../../src/features/knowledge/ArticleView.tsx) | Lector del artículo con índice de secciones y artículos relacionados. |
| [`src/features/knowledge/useArticulos.ts`](../../src/features/knowledge/useArticulos.ts) | Estado de carga del módulo (`cargando`, `lista`, `error`) y reintento. |
| [`src/features/knowledge/api.ts`](../../src/features/knowledge/api.ts) | `cargarArticulos` lee todas las páginas; `articuloContratoAUI` pasa cada artículo del contrato a la vista de la pantalla. |
| [`src/features/knowledge/data.ts`](../../src/features/knowledge/data.ts) | Nombres de categorías y estados, búsqueda (`buscarArticulos`), limpieza de Markdown (`limpiarLineaMarkdown`) y `formatFecha`. |
| [`src/features/knowledge/types.ts`](../../src/features/knowledge/types.ts) | `Articulo`: los campos del contrato que usa la pantalla, más `resumen` y `pasos`. |
| [`src/api/knowledge.ts`](../../src/api/knowledge.ts) | Cliente HTTP tipado según `contracts/knowledge/openapi.yaml` (`listarArticulos`, `crearArticulo`). |
| [`src/api/paginacion.ts`](../../src/api/paginacion.ts) | `leerTodasLasPaginas`: recorre `page`/`page_size` hasta que no haya `next` (compartido con Problemas). |
| [`src/api/knowledge.test.ts`](../../src/api/knowledge.test.ts) · [`src/features/knowledge/api.test.ts`](../../src/features/knowledge/api.test.ts) · [`src/features/knowledge/KnowledgePage.test.tsx`](../../src/features/knowledge/KnowledgePage.test.tsx) | Pruebas (Vitest) del cliente, de la conversión de datos y de la pantalla. |
| [`src/features/access/navegacion.ts`](../../src/features/access/navegacion.ts) | La pestaña `knowledge` es visible para cualquier persona con sesión. |
| [`src/App.tsx`](../../src/App.tsx) | Renderiza `<KnowledgePage />` cuando `tabActual === 'knowledge'`. |

---

## 3. Conexión con el backend (`services/knowledge`)

- **Contrato OpenAPI:** [`contracts/knowledge/openapi.yaml`](../../../contracts/knowledge/openapi.yaml).
- **Ruta base:** `/api/knowledge/v1`. En desarrollo, Vite manda `/api/knowledge` a `VITE_API_KNOWLEDGE_URL` (por omisión `http://localhost:8006`, ver [`frontend/.env.example`](../../.env.example)).
- **Autenticación:** el cliente añade `Authorization: Bearer <JWT>` de la sesión de Accesos en cada petición. Cuando el servicio active la validación del JWT, solo devolverá lo que la audiencia del usuario puede ver; la pantalla no necesita cambios para eso.
- **Paginación:** `page` (desde 1) y `page_size` (máximo 100). El cliente avanza por número de página y no sigue la URL de `next`, porque el backend la arma con su propio host.
- **Contenido:** `contenido` es Markdown. La primera línea es el resumen y el resto son los pasos, sin las marcas de lista (`1. `, `- `, `* `) ni de encabezado (`## `).

### Estado de integración

| Endpoint | Función cliente | Integrado en UI |
|---|---|---|
| `GET /articulos/` | `listarArticulos()` | ✅ Lista, filtros, borradores y lector (todas las páginas) |
| `GET /articulos/?q=` | `listarArticulos({ q })` | ⏳ El servicio todavía responde 400 a `q` (#275); mientras tanto la búsqueda se hace en la pantalla |
| `GET /soluciones/` | — | ⏳ Aún no existe en el servicio (#275) |
| `POST /articulos/` | `crearArticulo()` | 🔧 Disponible en el cliente; pendiente de exponer en la UI (crear borrador) |
| `GET /articulos/{id}/` | — | 🔧 No hace falta: el lector usa los datos de la lista |
| `PATCH /articulos/{id}/` | — | 🔧 Pendiente: editar un borrador |

### Datos que el contrato no tiene

El contrato v0 no tiene autor legible, consultas ni valoraciones (*¿Te resultó útil?*). Por eso la pantalla ya no muestra porcentajes de utilidad, número de consultas ni los rankings *Más útiles* / *Necesitan mejora*: con datos reales esos números siempre eran cero. En su lugar muestra lo que sí entrega el servicio (estado, audiencia, categoría y fechas).

---

## 4. Cómo probar localmente

Desde la carpeta `frontend/`:

```bash
# Pruebas del módulo de Base de Conocimiento
npm run test -- src/api/knowledge.test.ts src/api/paginacion.test.ts src/features/knowledge

# Servidor de desarrollo
npm run dev
```

Para ver datos reales en `http://localhost:5173/?site=desk` hacen falta `services/access` (puerto 8002, para iniciar sesión) y `services/knowledge` (puerto 8006) con su base PostgreSQL. Cómo levantarlos está en el README de cada servicio. Las capturas se tomaron así, con artículos de ensayo en la base de `services/knowledge`.
