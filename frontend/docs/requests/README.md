# Gestión de Peticiones (Equipo 3 · Service Request Management)

Vista del Service Desk donde las personas piden servicios del catálogo, siguen su avance y califican la atención al cierre. Los agentes ven además la **cola de atención** con todas las peticiones de la empresa.

- **Origen de los datos:** las peticiones salen de **`services/requests`** con el contrato [`contracts/requests/openapi.yaml`](../../../contracts/requests/openapi.yaml).
- **Catálogo:** los 8 servicios del catálogo, con su categoría, SLA y campos adicionales, siguen fijos en [`data.ts`](../../src/features/requests/data.ts), porque el contrato v1 no expone esos datos.
- **Cómo se abre:** menú lateral → **Peticiones**. Todos los roles ven **Catálogo** y **Mis peticiones**; quien tiene `tickets:atender` (agentes y administrador) ve también **Cola de atención**.
- **Accesibilidad WCAG 2.1 AA:** auditoría con axe-core, teclado y lector de pantalla en [`accessibility.md`](accessibility.md).
- **Diseño responsivo** a 375, 768 y 1280 px: [sección 4](#4-diseño-responsivo).

## 1. Capturas

Tomadas de la app real el 1-dic-2026, a 1280 px salvo que se indique otro ancho. Los datos de prueba se crearon en `services/requests` local con la forma del contrato: una petición en cada estado.

| Captura | Qué muestra |
|---|---|
| [`peticiones-catalogo.png`](peticiones-catalogo.png) | Catálogo de servicios con su categoría, tiempo de entrega y si requiere aprobación |
| [`peticiones-formulario-errores.png`](peticiones-formulario-errores.png) | Formulario de una petición con los errores de validación; el foco va al primer campo con error |
| [`peticiones-estados.png`](peticiones-estados.png) | **Mis peticiones**: resumen (en trámite, por aprobar, resueltas) y la línea de vida de cada petición |
| [`encuesta-satisfaccion.png`](encuesta-satisfaccion.png), [`encuesta-respondida.png`](encuesta-respondida.png), [`encuesta-movil.png`](encuesta-movil.png) | Encuesta de satisfacción de una petición resuelta: antes de responderla, ya respondida y a 375 px |
| [`cancelar-peticion.png`](cancelar-peticion.png) | Diálogo **Cancelar petición** con el motivo |
| [`peticiones-cola-escritorio-1280.png`](peticiones-cola-escritorio-1280.png) | **Cola de atención** (agente) como tabla, con filtros por estado y búsqueda |
| [`peticiones-cola-tablet-768.png`](peticiones-cola-tablet-768.png), [`peticiones-cola-movil-375.png`](peticiones-cola-movil-375.png) | La cola como tarjetas a 768 y 375 px |
| [`peticiones-tablet-768.png`](peticiones-tablet-768.png), [`peticiones-movil-375.png`](peticiones-movil-375.png) | **Mis peticiones** a 768 y 375 px |
| [`requests.png`](requests.png) | Diseño original en Figma (referencia) |

![Mis peticiones con la línea de vida de cada petición](peticiones-estados.png)

## 2. Qué hace cada parte de la vista

| Parte | Qué hace |
|---|---|
| **Resumen** | Cuenta las peticiones **en trámite** (nueva, asignada, en proceso o reabierta), **por aprobar** y **resueltas** (resueltas o cerradas). Los números se anuncian al cambiar (`aria-live`). |
| **Catálogo de servicios** | Tarjetas con la categoría, el tiempo de entrega (SLA) y si el servicio requiere aprobación. Se filtra por categoría y por texto. **Solicitar** abre el formulario del servicio. |
| **Formulario** | Pide nombre, departamento, descripción, los campos propios del servicio (ej. «Servidor» y «Nivel de acceso») y un archivo opcional. Valida antes de enviar, lleva el foco al primer error y, si el servicio rechaza el alta, conserva lo capturado y muestra el motivo. |
| **Mis peticiones** | Una tarjeta por petición con su **folio** (`REQ-3F2A9C4E`, los primeros 8 caracteres del UUID), el servicio, el estado y la **línea de vida**: Nueva → (Aprobación) → Asignada → En proceso → Resuelta → Cerrada. El paso de aprobación solo aparece si el servicio la exige. |
| **Encuesta de satisfacción** | Aparece cuando la petición está **resuelta** o **cerrada** sin calificar: escala de 1 a 5 con caras y comentario opcional. Si estaba resuelta, calificarla la cierra. **No quedó resuelta: reabrir** la pasa a *Reabierta*. |
| **Cancelar petición** | En las peticiones en curso. Pide el motivo (lista de motivos frecuentes; con «Otro motivo» hay que escribirlo) y lo guarda en `motivo_cancelacion`. |
| **Cola de atención** | Solo para quien atiende. Muestra todas las peticiones, filtradas por estado y por folio, servicio, solicitante o departamento, con el número de resultados. Es de solo lectura. |

### Estados (contrato `EstadoEnum`)

| Valor en el contrato | Etiqueta | Color |
|---|---|---|
| `nuevo` | Nueva | Informativo (azul) |
| `asignado`, `en_proceso` | Asignada, En proceso | Petición (morado) |
| `resuelto` | Resuelta | Éxito (verde) |
| `cerrado` | Cerrada | Neutro |
| `reabierto` | Reabierta | Advertencia (ámbar) |
| `cancelado` | Cancelada | Contorno |

La aprobación va aparte (`estado_aprobacion`): `pendiente` se muestra como **Por aprobar** y `rechazado` como **No aprobada**, con el motivo del rechazo.

## 3. Conexión con el backend

Todo pasa por [`src/api/requests.ts`](../../src/api/requests.ts) con rutas relativas. El proxy de Vite (en desarrollo) y el ingress (en el clúster) mandan `/api/requests` al servicio de Peticiones.

| Acción en la vista | Llamada |
|---|---|
| Cargar **Mis peticiones** | `GET /api/requests/v1/peticiones/?solicitante_id=<sub>` (el usuario final solo recibe las suyas) |
| Cargar la **Cola de atención** | `GET /api/requests/v1/peticiones/` |
| Enviar el formulario | `POST /api/requests/v1/peticiones/` |
| Calificar | `POST /api/requests/v1/peticiones/{id}/encuesta/` |
| Reabrir o cancelar | `POST /api/requests/v1/peticiones/{id}/cambiar-estado/` (`reabierto`, o `cancelado` con `motivo_cancelacion`) |

Mientras carga, la vista lo anuncia (`role="status"`). Si el servicio no responde, muestra el error con **Reintentar**.

## 4. Diseño responsivo

La vista se probó a **375 px** (móvil), **768 px** (tablet) y **1280 px** (escritorio), sin scroll horizontal en ninguna. El menú lateral y la hamburguesa son del layout común (`ServiceDeskLayout`).

| Parte | Menos de 1024 px (móvil y tablet) | 1024 px o más (escritorio) |
|---|---|---|
| **Secciones** (Catálogo, Mis peticiones, Cola) | Botones a todo el ancho, uno debajo del otro | En una fila |
| **Resumen** | Tres indicadores en una fila, debajo del saludo | A la derecha del saludo |
| **Línea de vida** | Vertical: un paso por renglón (debajo de 640 px) | Horizontal |
| **Encuesta** | Solo las caras, con «Muy mala ↔ Excelente» debajo (debajo de 640 px); el texto de cada opción sigue disponible para lectores de pantalla | Cara y texto en cada opción |
| **Cola de atención** | **Tarjetas** (`<ul aria-label="Cola de atención de peticiones">`): folio, servicio, estado y aprobación, solicitante y fecha | **Tabla** con `scope="col"`; si no cabe, se desplaza dentro de su tarjeta |
| **Diálogo «Cancelar petición»** | Centrado, con scroll interno; los botones se apilan | Botones en una fila |

La cola decide entre tabla y tarjetas con `useMediaQuery(ESCRITORIO)` (`src/lib/useMediaQuery.ts`), para no dejar las dos en el DOM. Lo demás usa clases responsivas de Tailwind.

| Móvil (375 px) | Tablet (768 px) |
|---|---|
| ![Mis peticiones a 375 px](peticiones-movil-375.png) | ![Cola de atención como tarjetas a 768 px](peticiones-cola-tablet-768.png) |

## 5. Archivos

| Archivo | Responsabilidad |
|---|---|
| `src/features/requests/RequestsPage.tsx` | Página del módulo: resumen, secciones, avisos y errores |
| `src/features/requests/useRequests.ts` | Carga las peticiones y ejecuta las acciones (enviar, calificar, reabrir, cancelar) |
| `src/features/requests/api.ts` | Convierte el contrato a los tipos de la vista y arma las peticiones al servicio |
| `src/features/requests/ServiceCatalog.tsx` | Catálogo con filtros |
| `src/features/requests/RequestForm.tsx` | Formulario con validación |
| `src/features/requests/RequestList.tsx` | Mis peticiones, encuesta y cancelación |
| `src/features/requests/RequestLifecycle.tsx` | Línea de vida de una petición |
| `src/features/requests/RequestQueue.tsx` | Cola de atención (tabla o tarjetas) |
| `src/features/requests/data.ts`, `types.ts` | Catálogo fijo, estados, folio legible y tipos de la vista |
| `src/components/closure/` | Encuesta de satisfacción y diálogo de cancelación, compartidos con Incidencias |
| `src/api/requests.ts` | Cliente HTTP del contrato |

## 6. Pendientes conocidos

- **Nombre del solicitante:** la API de Peticiones solo devuelve el UUID de Accesos (`solicitante_id`), así que la vista muestra los primeros 8 caracteres. El UUID completo queda en el `title`. Cuando se cruce con el directorio de Accesos se podrá mostrar el nombre y el departamento.
- **Catálogo:** sigue fijo en el frontend. El backend tiene `/api/requests/v1/servicios/`, pero sin categorías, SLA ni campos adicionales.
- **Aprobar y asignar:** la cola es de solo lectura. El contrato ya tiene `aprobar`, `rechazar` y `asignar`, pero la vista aún no los usa.
