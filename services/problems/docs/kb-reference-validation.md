# Validación de `articulo_kb_id` contra Knowledge — propuesta de #265

**Estado:** propuesta. La API de Problems **no cambia**: `articulo_kb_id` se sigue
guardando como texto, sin consultar Knowledge, como dice el contrato v1.0.0.
Este incremento solo añade el cliente `core.knowledge`, que **no está conectado** a
`POST /errores-conocidos/` ni a `PATCH /errores-conocidos/{id}/`.

## Bloqueos

1. **El contrato congelado dice que no se valida.** `contracts/problems/openapi.yaml`
   (v1.0.0): "Los IDs de otros servicios (`asignado_a_id`, `incidente_id`,
   `articulo_kb_id`) son texto y no se validan contra su servicio dueño". Validar
   cambia un comportamiento observable aunque los códigos HTTP coincidan.
2. **Knowledge niega hoy toda consulta.** En `services/knowledge/core/permissions.py`,
   `articles.retrieve` no tiene permisos acordados (`None`): con un JWT válido KB
   responde 403. El contrato de KB lo declara (`implementada-acceso-denegado-sin-matriz`,
   "identidad delegada entre servicios pendiente de Accesos"). Conectado hoy, ningún
   error conocido podría guardar una referencia a KB.

## Cuándo se validaría y cómo se representa el UUID

- Solo si `articulo_kb_id` viene en el cuerpo y no es `""`. `""` quita el vínculo y no
  consulta KB.
- Formato: el UUID canónico del artículo, en minúsculas con guiones, tal como lo
  devuelve KB (`10900000-0000-4000-8000-000000000002`). Se guarda literal; no se
  normalizan mayúsculas, llaves, `urn:uuid:` ni espacios.
- Se aceptaría solo un artículo **publicado** (visibilidad `empresa` o `soporte`).
  KB no tiene estado "retirado": se trata como `archivado`.
- En PATCH la consulta iría **antes** del `select_for_update`, para no retener la fila
  mientras se espera a KB.

## Comportamiento propuesto

Los textos y el código `conocimiento_no_disponible` son propuesta; no se exponen en la
API en este incremento.

| Caso | Resultado del cliente | Problems devolvería | ¿En el contrato v1.0.0? |
|---|---|---|---|
| UUID mal formado o texto libre (`KB-128`) | `InvalidArticleId`, sin red | 400 `datos_invalidos`, `campos.articulo_kb_id`: "Debe ser el UUID de un artículo de KB." | 400 sí; **restringe la entrada** (el esquema no tiene `format: uuid`) |
| `""` | no se consulta | 201 / 200, como hoy | Sí |
| Publicado | `publicado` | 201 / 200 | Códigos sí; contradice "no se validan" |
| Borrador | `borrador` | 400, campo: "El artículo de KB no está publicado." | 400 sí; cambio observable |
| Archivado ("retirado") | `archivado` | 400, campo: "El artículo de KB está archivado." | 400 sí; cambio observable |
| 404: inexistente o fuera de la audiencia | `no_encontrado` | 400, campo: "No existe el artículo de KB o no tienes acceso a él." | 400 sí; cambio observable |
| 403 de KB | `sin_permiso` | 400, campo: "No tienes permiso para consultar este artículo de KB." | 400 sí; hoy ocurriría siempre (bloqueo 2) |
| 401 de KB | `no_disponible` (`http_401`) | 503 `conocimiento_no_disponible` | **No documentado** |
| Timeout | `no_disponible` (`timeout`) | 503 `conocimiento_no_disponible`: "No se pudo verificar el artículo en la Base de Conocimiento. Intenta más tarde." | **No documentado** |
| KB caído o 5xx | `no_disponible` (`conexion`, `http_5xx`) | 503, igual | **No documentado** |
| Respuesta inesperada: redirección, JSON inválido, cuerpo > 1 MiB, `id` distinto, estado o visibilidad desconocidos, otro código | `no_disponible` (`redireccion`, `json_invalido`, `cuerpo_excesivo`, `id_distinto`, `respuesta_invalida`, `http_<código>`) | 503, igual | **No documentado** |
| Falta o es inválida `KB_BASE_URL` / `KB_TIMEOUT_SECONDS` | `no_disponible` (`configuracion`) | 503, igual | **No documentado** |
| Sin credencial validada | `no_disponible` (`identidad`) | No ocurre tras la autenticación de Problems | — |

El 503 de esas rutas solo describe `identidad_no_disponible`. Nunca se da por buena una
referencia que KB no confirmó.

## Cliente `core.knowledge`

- `check_article(article_id, authorization)` devuelve `ArticleCheck(status, reason)`.
  `status` es `publicado`, `borrador`, `archivado`, `no_encontrado`, `sin_permiso` o
  `no_disponible`; `reason` solo se llena en `no_disponible`. `is_linkable` solo es
  verdadero para `publicado`.
- `check_article_for_request(request, article_id)` reenvía el `Authorization: Bearer`
  únicamente si la autenticación de Problems ya aceptó la petición.
- Destino: `KB_BASE_URL` (obligatoria al usarse, sin valor por omisión; `http`/`https`,
  sin credenciales, query ni fragment). Se lee en cada uso, no al arrancar: si falta,
  el servicio arranca y la consulta da `no_disponible` (`configuracion`).
- Como el cliente reenvía el Bearer del usuario, `KB_BASE_URL` debe apuntar a la red
  interna del clúster (p. ej. `http://knowledge:8006`) o usar `https`.
- `KB_TIMEOUT_SECONDS`: entero de 1 a 10, 3 por omisión. Es timeout de socket, no un
  presupuesto total contra respuestas lentas por fragmentos.
- La ruta se arma solo con el UUID validado: `{KB_BASE_URL}/api/knowledge/v1/articulos/{id}/`.
- Sin proxies del entorno ni redirecciones: un 3xx no puede llevar el token a otro host.
- Comprueba que el `id` devuelto sea el UUID pedido. Junto con la `KB_BASE_URL` fija por
  stack y la verificación de `empresa` que hace KB sobre el JWT, evita asociar contenido
  de otro stack.
- El log solo registra `knowledge_unavailable reason=<causa>`: ni token, ni cabeceras,
  ni URL, ni el UUID.
- `urllib` de la biblioteca estándar; sin dependencias nuevas. No añade carga de `.env`.

## Evidencia

Las pruebas de `tests/test_knowledge_client.py` son **simuladas**: un servidor HTTP en
loopback devuelve respuestas programadas para cada fila de la tabla, redirecciones,
proxies del entorno, configuración inválida y credenciales mal formadas, y comprueban
que el token no llega a los logs. **No hay prueba contra una KB real**: requiere la
matriz de permisos y un JWT real de Accesos, que no se inventa.

## Pendiente para la parte B

1. Propuesta de cambio de contrato de Problems (validación, formato UUID y 503
   `conocimiento_no_disponible`) con revisión de Frontend, Incidencias, Eventos y
   Knowledge.
2. Matriz de permisos de `articles.retrieve` acordada entre Accesos y KB.
3. Conectar el cliente a POST y PATCH y adaptar las pruebas de texto libre de
   `articulo_kb_id`, cuando 1 y 2 estén aprobados.
4. Prueba de integración contra KB real con un JWT real de Accesos, marcada aparte y
   separada de la evidencia simulada.

Referencia #265; no completa esa issue.
