# Uso confirmado — propuesta #263

Extensión propuesta antes de implementar la API; no representa aceptación de
consumidores ni una prescripción de ITIL. Reutiliza la persistencia ArticleUsage
del [PR #383](https://github.com/help-chair/help-chair/pull/383) y la identidad del
[PR #315](https://github.com/help-chair/help-chair/pull/315), pendientes al preparar
este aporte. No se duplican modelos, migraciones, autenticación o permisos.

POST `/api/knowledge/v1/articulos/{id}/usos/` confirma explícitamente el uso del
artículo, con cuerpo obligatorio que contiene solo `interaccion_id` UUID con
guiones. No acepta actor, empresa, fecha, origen libre, comentarios ni voto.
Actor y empresa proceden exclusivamente de la identidad humana JWT validada y
del stack. No hay acuerdo de delegación/identidad de servicios: Eventos (#78),
Incidencias, Problems y Frontend son consumidores potenciales, sin emisor ni UI
implementados aquí. Un nombre de origen no autentica un servicio.

Identidad idempotente: empresa + actor + interacción. El artículo de la ruta es
todo el contenido semántico de la confirmación. Otra persona puede reutilizar un
UUID sin recuperar ni conocer registros ajenos. Un nuevo uso requiere otro UUID;
el cliente conserva el mismo al reintentar una confirmación. 201 crea, 200 devuelve
la misma fila/fecha sin save y 409 indica otro artículo para la misma identidad,
sin revelar su referencia ni sobrescribir. No hay GET de usos por UUID.

Respuesta mínima propuesta: `id` entero positivo canónico y estable del uso,
`interaccion_id`, `articulo_id` y `registrado_en` UTC. El id permitirá referenciar
una confirmación en futuras entregas; no concede acceso ni habilita valoración.
No expone actor/empresa, ni añade contadores al DTO del artículo.

Cada llamada, incluidos reintentos, exige operación y audiencia autorizadas y
artículo publicado/accesible. Archivo, borrador o pérdida de audiencia da 404;
pérdida de permiso da 403, identidad inválida/ausente 401. Ni soporte registra
usos de borradores. UUID/cuerpo/query inválidos dan 400; falta de esquema/tabla
o caída de BD da 503 saneado, nunca un éxito vacío. La política sigue denegada
sin matriz acordada, incluso para administrador. Sin permisos/scopes inventados.

Bloqueo transaccional de artículo y unicidad SQL de #383 serializan reintentos y
archivo. La colisión entre artículos se resuelve con savepoint, sin transacción
rota, efectos parciales o sobrescritura. No se valida mediante una BD ajena.

COUNT de filas por artículo significa confirmaciones únicas, no visitas,
personas únicas, utilidad o resolución comprobada. Consultar, buscar o sugerir
no registra uso automáticamente. Votos (#264) y métricas (#266) quedan fuera.
Se propone conservar filas sin purga automática mientras se requiera deduplicar;
plazo, eliminación y destino de agregados requieren acuerdo. Archivar no elimina
usos; una purga perdería la garantía ante reintentos antiguos. No se afirma una
retención legal aprobada ni se borra información operativa en este aporte.
