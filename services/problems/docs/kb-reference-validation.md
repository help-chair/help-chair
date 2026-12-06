# Validación de `articulo_kb_id` contra Knowledge (#265)

**Estado:** implementada (parte B de #265, contrato de Problems 1.1.0). La parte A añadió
el cliente `core.knowledge`; la parte B lo conecta a `POST /errores-conocidos/` y a
`PATCH /errores-conocidos/{id}/`.

El antiguo bloqueo de Knowledge (negaba toda consulta por falta de matriz) quedó resuelto
con #479, que implementó la matriz de KB. El del contrato congelado se resuelve con la
versión 1.1.0 de `contracts/problems/openapi.yaml`.

## Cuándo se valida

- Solo si `articulo_kb_id` viene en el cuerpo y no es `""`. `""` quita el vínculo y no
  consulta KB. Un PATCH sin `articulo_kb_id` tampoco consulta KB.
- Formato: UUID de 36 caracteres con guiones. Se aceptan mayúsculas (Frontend envía
  `toUpperCase()`) y se guarda en minúsculas, como lo devuelve KB. Es la única
  normalización: llaves, `urn:uuid:`, espacios, el UUID sin guiones o cualquier otro texto
  dan 400 sin consultar KB.
- Solo se acepta un artículo **publicado** (visibilidad `empresa` o `soporte`). KB no tiene
  estado "retirado": se trata como `archivado`.
- Los valores guardados antes de 1.1.0 (texto libre) se devuelven tal cual; solo se
  validan si se vuelven a enviar.

## Orden en la petición

1. Autenticación y matriz de autorización (#478). Un usuario sin permiso recibe 403 y
   KB no se consulta.
2. Validación del cuerpo, incluido el formato de `articulo_kb_id` (400 sin consultar KB).
3. Consulta a KB, sin transacción ni bloqueos: en PATCH va **antes** del
   `select_for_update`, para no retener filas mientras se espera a KB.
4. Transacción con bloqueo del problema (y del error conocido en PATCH); se repiten la
   autorización y la validación, y se guarda.

Entre la consulta y el guardado el artículo podría archivarse en KB; sin una transacción
entre servicios esa ventana no se puede cerrar.

## Respuestas

| Caso | Resultado del cliente | Respuesta de Problems |
|---|---|---|
| Texto libre o UUID mal formado (`KB-128`, llaves, `urn:uuid:`, espacios) | `InvalidArticleId`, sin red | 400 `datos_invalidos`, `campos.articulo_kb_id`: "Debe ser el UUID de un artículo de KB." |
| `""` | no se consulta | 201 / 200 |
| Publicado | `publicado` | 201 / 200; se guarda en minúsculas |
| Borrador | `borrador` | 400, campo: "El artículo de KB no está publicado." |
| Archivado ("retirado") | `archivado` | 400, campo: "El artículo de KB está archivado." |
| 404: inexistente o fuera de la audiencia | `no_encontrado` | 400, campo: "No existe el artículo de KB o no tienes acceso a él." |
| 403 de KB | `sin_permiso` | 400, campo: "No tienes permiso para consultar este artículo de KB." |
| 401 de KB, timeout, KB caído, 5xx, redirección, JSON inválido, cuerpo > 1 MiB, `id` distinto, estado o visibilidad desconocidos, otro código | `no_disponible` | 503 `conocimiento_no_disponible`: "No se pudo verificar el artículo en la Base de Conocimiento. Intenta más tarde." |
| Falta o es inválida `KB_BASE_URL` / `KB_TIMEOUT_SECONDS` | `no_disponible` (`configuracion`) | 503, igual |

Con 400 o 503 no se guarda nada. Nunca se da por buena una referencia que KB no confirmó.
El 503 de esas dos rutas documenta ahora `identidad_no_disponible` y
`conocimiento_no_disponible` (respuesta `VerificacionNoDisponible` del contrato).

## Cliente `core.knowledge`

- `check_article(article_id, authorization)` devuelve `ArticleCheck(status, reason)`.
  `status` es `publicado`, `borrador`, `archivado`, `no_encontrado`, `sin_permiso` o
  `no_disponible`; `reason` solo se llena en `no_disponible`. `is_linkable` solo es
  verdadero para `publicado`.
- `check_article_for_request(request, article_id)` reenvía el `Authorization: Bearer`
  únicamente si la autenticación de Problems ya aceptó la petición.
- Destino: `KB_BASE_URL` (obligatoria al usarse, sin valor por omisión; `http`/`https`,
  sin credenciales, query ni fragment). Se lee en cada uso, no al arrancar: si falta,
  el servicio arranca y la consulta da `no_disponible` (`configuracion`), es decir, 503.
  `compose.yaml` la declara opcional (`${KB_BASE_URL:-}`); valores de ejemplo en
  `.env.example`.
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

Toda la evidencia de este cambio es **simulada**; no hay prueba contra una KB real.

- `tests/test_knowledge_client.py`: el cliente contra un servidor HTTP en loopback que
  devuelve respuestas programadas para cada fila de la tabla, redirecciones, proxies del
  entorno, configuración inválida y credenciales mal formadas; comprueba que el token no
  llega a los logs.
- `tests/test_known_error_kb_validation.py`: las rutas de alta y PATCH con la consulta a KB
  sustituida (una prueba por fila, en POST y en PATCH), que `""` y un PATCH sin el campo no
  consultan KB, la normalización a minúsculas, que un 503 no cambia la base de datos, que
  un 403 de la matriz no consulta KB y que KB se consulta antes de cualquier
  `select_for_update`. Algunas pasan además por el cliente real contra el servidor
  simulado, para comprobar que llega el Bearer de la petición.
- `conftest.py` borra `KB_BASE_URL` en cada prueba, así que ninguna llega a una KB real
  aunque el `.env` privado la defina.

## Pendiente

- Prueba de integración contra una KB real con un JWT real de Accesos, marcada aparte y
  separada de la evidencia simulada. No se inventan tokens ni claves para hacerla.
