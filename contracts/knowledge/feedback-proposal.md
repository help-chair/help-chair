# Propuesta de valoración por interacción — #264

Propuesta revisable, registrada antes del modelo. No constituye acuerdo de
consumidores, matriz de permisos ni una regla prescrita por ITIL.

## Unidad y operación

PUT `/api/knowledge/v1/articulos/{id}/usos/{interaccion_id}/valoracion/`
acepta exclusivamente `{"util": true}` o `{"util": false}` (booleano JSON
estricto). No admite query, texto libre, actor, empresa o fechas en el cuerpo.
La identidad RS256 validada aporta actor y empresa del stack. No se admite una
identidad de servicio/delegación inventada. El uso debe existir para ese actor,
empresa y artículo: conocer un UUID no concede acceso. Ausente/ajeno devuelve
404 indistinguible, sin crear un uso implícito.

Cada uso confirmado tiene como máximo una valoración vigente. Primera escritura
201; PUT idéntico 200 sin guardar ni cambiar fechas; PUT opuesto autorizado 200
sustituye el booleano en la misma fila. No se acumulan votos ni se modifica el
uso o artículo. Se propone permitir cambios mientras el artículo siga publicado
y accesible y el actor conserve autorización. Archivo, pérdida de audiencia,
operación o identidad impiden también repeticiones y cambios.

Un actor con varias interacciones puede tener varias valoraciones del artículo.
La métrica representa interacciones, no personas únicas. El UUID lo elige el
cliente para el uso; no acredita una lectura humana ni previene abuso mediante
nuevos UUID. No hay cuotas, atestación de interacción, voto global por artículo
o prevención de abuso adicional en esta contribución.

## Concurrencia y fallos

Orden local: artículo → uso → valoración, dentro de una transacción. Es compatible
con usos y archivo, que bloquean primero el artículo. Unicidad SQL por uso;
sin contadores incrementales. La serialización de respuesta pertenece a la
transacción: un fallo revierte la escritura. BD no disponible devuelve 503
saneado. #266 calculará agregados de filas únicas y el último valor vigente.

PUT expresa el valor deseado actual. Dos valores opuestos concurrentes se
serializan; vence el último PUT procesado bajo lock. Un reintento antiguo opuesto
puede sustituir un cambio posterior: no se promete orden causal, compare-and-swap
ni idempotencia de comandos con versiones. Repetición idéntica es sin escritura;
clientes deben serializar cambios. Un protocolo de versiones requeriría otro
acuerdo y contrato antes de prometer prevención de reordenamiento.

## Datos, retención y límites

Solo referencia local al uso, booleano y fechas de creación/último cambio UTC.
Identidad y artículo se obtienen del uso, sin duplicarlos ni recopilar datos
personales nuevos. FK local PROTECT conserva la referencia; no hay FK externa.
Se propone conservar valoración junto con uso mientras se acuerda retención:
sin purga automática. Plazo, eliminación de identidad y agregados anonimizados
quedan pendientes; no se afirma cumplimiento de una política todavía inexistente.
Revertir la migración nueva elimina valoraciones; no es rollback operativo seguro.

Las asociaciones de operación/audiencia permanecen None en producción. Positivos
solo en ensayo explícito con JWT real y filtro real; no se inventan scopes KB.
Frontend conserva su botón; Eventos #78 conserva el retorno a clasificación.
Esta operación no activa esos flujos ni acredita integración visual o testing.
