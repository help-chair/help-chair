# Política de autorización #255

El módulo adapta su consumidor al sexto permiso `tickets:resolver` publicado por
Accesos en PR527, sin modificar el emisor, sus roles ni su catálogo. La
[matriz inicial](https://github.com/help-chair/help-chair/blob/e004bfc/contracts/knowledge/authorization.md)
registra el incremento histórico anterior a este permiso. La autorización actual
se expresa por capacidades firmadas, empresa y objeto; el claim `rol` sigue
validándose y sirve para auditoría, pero no decide acceso.

## Operaciones y capacidades

Las cinco operaciones de lectura requieren `tickets:ver` y al menos una capacidad
de soporte: `tickets:atender`, `tickets:escalar`, `tickets:resolver` o
`empresa:configurar`. El lector final habitual, con solo `tickets:ver`, no accede.
`usuarios:administrar` no abre el módulo.

Crear problema y añadir vínculo exigen `tickets:escalar`. Sin `tickets:resolver`
ni `empresa:configurar`, el alta es manual sin causa confirmada ni responsable.
Con `tickets:resolver` se permite asignación vacía o propia; asignar a otra persona
requiere `empresa:configurar`. Configurar no sustituye `tickets:escalar` para crear.
La cuenta técnica de Eventos conserva sus permisos habituales de N1 y las mismas
restricciones; no puede atribuir una operación a otro principal.

Editar contenido, cambiar estado, retirar vínculos y crear/editar errores conocidos
requieren `tickets:atender` + `tickets:resolver` y responsabilidad del problema.
`empresa:configurar` permite operar sobre otro responsable, conservando ambos
permisos técnicos. La empresa siempre coincide con ACCESS_IDENTITY y el JWT
verificado; un dato del cliente no selecciona otro stack.

Tomar un problema libre exige `tickets:atender` + `tickets:resolver`, un PATCH
exclusivo de asignación y destino igual al `sub`. Sin capacidad administrativa no
se puede reasignar a otra persona ni liberar el problema. Reasignar o liberar
exige `empresa:configurar`; esa modificación exclusiva no exige permisos técnicos.
Modificar contenido simultáneamente exige además `tickets:atender` + `tickets:resolver`.

## Propiedad, identidad y verificación

La responsabilidad se comprueba bajo bloqueo del problema; los errores conocidos
bloquean padre antes que hijo para serializar su autorización con una reasignación.
Se mantienen la toma exclusiva, transacciones, validaciones, referencias externas
por ID, protección de vínculos históricos y conflictos de estado. No se consulta
la BD de otro servicio.

Se conservan 401 de identidad inválida, 403 de permisos y 503 de identidad no
disponible en el wrapper runtime. El catálogo aceptado contiene los seis permisos
actuales; permisos desconocidos o duplicados continúan rechazándose. Los verbos
no enrutados conservan 405 tras autenticar; operaciones desconocidas se deniegan.
La auditoría mínima tras commit contiene actor, operación y recurso, sin cuerpos,
correos, cabeceras ni tokens.

Ejecutar las pruebas de autorización, identidad y regresiones de los endpoints con
PostgreSQL aislado. El entorno privado del proceso o del contenedor proporciona
SECRET_KEY, DATABASE_URL, ALLOWED_HOSTS, JWKS_URL, JWT_ISSUER y EMPRESA_ID; no copiar
claves privadas de Accesos ni guardar valores en Git o evidencia.
