# Núcleo editorial de artículos

`transition_article(identifier, target)` adapta las transiciones del aporte local
#261 a los identificadores ingleses integrados. Solo acepta destinos publicado y
archivado. Es una función ORM: el llamador confiable debe autorizar previamente
identidad, operación y acceso al recurso. No incorpora autenticación ni una
asociación de roles o permisos; conocer un UUID no concede autorización.

La transacción bloquea primero Article y, para una publicación nueva, su Category.
Publicar exige borrador, categoría activa y todos los datos que valida full_clean,
incluida autoría ya existente. No toma ni inventa autor. Archivar admite borrador
incompleto o publicado. Publicar un archivado genera el Conflict existente con
código transicion_no_permitida (409); un recurso ausente conserva DoesNotExist y
los datos inválidos generan ValidationError de Django para que el futuro llamador
los adapte. No se modifica el handler HTTP integrado.

Repetir el destino actual no ejecuta save ni altera fechas; tampoco revalida una
categoría desactivada después de publicar. Cada transición nueva conserva campos
ajenos, valida el modelo y guarda estado y fechas dentro de la transacción. Una
fecha de origen futura incompatible provoca rechazo y rollback, sin modificar el
reloj. Con transacción externa, la durabilidad y liberación de locks ocurren al
commit externo; el llamador no debe confirmar antes de ese punto.

Pruebas propuestas: límites del modelo, categoría, autoría, reintentos sin UPDATE,
rollback después de escritura y del llamador, serialización de acciones y edición,
y carreras de categoría. Usan conexiones PostgreSQL independientes, timeout y
sondeo acotado de pg_blocking_pids para acreditar esperas reales. La categoría
puede desactivarse después del commit: el lock no promete mantenerla activa para
siempre. Los datos publicados de ensayo usan fechas pasadas explícitas.

Este incremento parcial de #261 no añade endpoints, migraciones, modelos,
permisos, contrato o integración de consumidores. La aceptación del ciclo
editorial y de su autorización completa sigue siendo trabajo independiente.

Las dos carreras edición/publicación invocan el ArticleViewSet existente mediante
APIView y APIRequestFactory, con las credenciales reales de la fixture api.
Ejecutan autenticación, guardas, queryset y serializer de la vista; no acreditan
el despacho de URL o middleware de un cliente HTTP completo.

La base verificada conserva la política provisional del CRUD. Estas carreras
acreditan su serialización y el recorrido de la vista, sin demostrar activación
JWT, una matriz de permisos acordada o autorización segura del endpoint.
