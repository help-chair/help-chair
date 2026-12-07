# Política de autorización #255

Implementa la [matriz adoptada](https://github.com/help-chair/help-chair/blob/e004bfc/contracts/knowledge/authorization.md),
propuesta para integración mediante PR477. No cambia el JWT ni el catálogo de Accesos.
Los documentos de activación anteriores describen el incremento histórico de cierre
por defecto y se leen junto con esta política.

Las cinco operaciones de lectura requieren tickets:ver y rol N1/N2/administrador.
Crear problema y añadir vínculo exigen tickets:escalar. N1 registra solo el alta
manual, sin causa confirmada ni responsable; conserva prioridad/descripción válidas.
N2 crea sin asignación o para sí mismo. La cuenta técnica con rol N1 cumple las
mismas restricciones y no puede atribuir una operación a otro principal.

Editar, cambiar estado, retirar vínculos y crear/editar errores conocidos requiere
tickets:atender y N2 responsable del problema o administrador. Se mantiene la
lectura del mismo stack para N1; el usuario final no accede al módulo de Problems.
La empresa siempre coincide con ACCESS_IDENTITY y el JWT verificado.

N2 toma un problema libre con PATCH y únicamente asignado_a_id igual a su sub.
No puede reasignarlo a otra persona ni dejarlo sin responsable. Administrador
requiere empresa:configurar para cambiar asignación; si cambia además otros
campos requiere tickets:atender. Asignar un responsable al crear también requiere
empresa:configurar para administrador. La responsabilidad se comprueba bajo bloqueo
del problema; los errores conocidos bloquean padre antes que hijo para serializar
su autorización con una reasignación. No se consulta la BD de otro servicio.

Las validaciones, protección de vínculos históricos y conflictos de estado siguen
vigentes. Los verbos no enrutados conservan 405 tras autenticar. Operaciones
desconocidas siguen denegadas. Auditoría mínima tras commit: actor, operación y
recurso, sin cuerpos, correos, cabeceras ni tokens.

Ejecutar las pruebas de autorización, identidad y regresiones de los endpoints con
PostgreSQL aislado. Una configuración privada de .env o del contenedor proporciona
SECRET_KEY, DATABASE_URL, ALLOWED_HOSTS, JWKS_URL, JWT_ISSUER y EMPRESA_ID; no copiar
claves privadas de Accesos ni guardar valores en Git o evidencia.
