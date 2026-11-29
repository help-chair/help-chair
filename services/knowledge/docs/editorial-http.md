# Acciones HTTP editoriales — propuesta #261

Propuesta previa a la implementación, pendiente de consumidores. POST
`/api/knowledge/v1/articulos/{id}/publicar/` y `/archivar/`: UUID canónico,
cuerpo ausente o JSON `{}`, sin parámetros de consulta ni campos de cliente.
Respuesta200: DTO Articulo existente. Borrador→publicado exige modelo completo,
autor existente y categoría activa; borrador/publicado→archivado conserva autor,
contenido y última publicación. Mismo destino devuelve200 sin escritura ni fechas
nuevas; publicado desde archivado409. PATCH no acepta estados. Sin nuevos modelos.

Usar exclusivamente `articles.editorial.transition_article` integrado por PR369.
La capa HTTP autoriza y filtra antes de bloquear Article; la función canónica
bloquea después Category cuando corresponde. Serializar en la transacción externa
para revertir también fallos posteriores a save. No cambiar autor por el actor.
Errores existentes codigo/detalle/campos:400 datos_invalidos (UUID/entrada/modelo),
401 no_autenticado,403 no_permitido,404 no_encontrado (ausente/no visible),
409 transicion_no_permitida y503 servicio_no_disponible (BD).

## Dependencia segura

PR315 (head `6e3f082`) sigue abierto al cotejo.
Este aporte no copia sus archivos ni habilita el CRUD provisional. Las acciones
usan AccessAuthentication integrado y carga diferida de OperationPermission,
ArticlePermission/article_scope/visible_articles de315. Sin esa política confiable
se deniega; nunca heredar AllowAll provisional. Identidad válida requiere firma
RS256/configuración real. La operación debe estar asociada en OPERATION_PERMISSIONS
y el alcance de ARTICLE_SCOPES debe incluir soporte; empresa sola no permite actuar.
Entradas ausentes en las tablas significan None/denegación. No se inventan scopes
KB, privilegios administrativos o configuración para saltar permisos.

Pablo confirmó que NO existe matriz acordada. Integrar315 por sí solo tampoco
habilita publicar/archivar: esas dos asociaciones siguen pendientes. Ensayo positivo
solo en snapshot privado con archivos canónicos315 fijados por SHA y asociaciones
de fixture; no sustituir el filtro ni la autenticación. Un adaptador de contexto
de política pasa el principal autenticado y el identificador de operación a los
helpers315, sin modificar la identidad ni conceder permisos por UUID/cuerpo.

Contrato se propone en rama separada desde develop. Frontend conserva DTO español,
Bearer y errores; el cliente Knowledge actual ofrece lista/alta y lee todas las
páginas, sin estas acciones visuales. No se añaden campos al DTO ni recorrido UI.
Pendientes externos: revisión de rutas/ciclo/errores, integración315, matriz,
revisión de consumidores e integración visual. No publicación operativa o despliegue.
