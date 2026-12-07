# Identidad y autorización — #255

## Política implementada en esta contribución

La [matriz inicial adoptada por Pablo](https://github.com/help-chair/help-chair/blob/e004bfc/contracts/knowledge/authorization.md)
(PR477) registra el incremento anterior a `tickets:resolver`. Este servicio implementa
diez operaciones de política: listar, consultar,
crear y editar artículos; publicar y archivar; consultar soluciones; registrar
usos y valoraciones; consultar métricas agregadas mediante sus dos GET (#266/PR528). La publicación de esta contribución no acredita integración,
despliegue, aceptación de todos los consumidores ni UAT.

`core.permissions` exige permisos firmados y empresa
del stack. `articles.access` filtra antes de buscar, contar y paginar. Un lector
con `tickets:ver` consulta publicados empresa; soporte requiere además
`tickets:atender`. Sin `tickets:resolver`, soporte añade solo sus propios borradores; con este
permiso ve todos los estados. No se crean scopes KB. `articles.metrics` exige
`tickets:ver` + `tickets:atender` + `tickets:resolver`; conserva filtros, agregados
y privacidad de PR528, sin exigir `tickets:escalar`.

Crear/editar exige `tickets:atender`; sin `tickets:resolver` solo se crea soporte
y se editan borradores propios. Con `tickets:resolver` se pueden editar borradores
de cualquier autor. El autor siempre
procede del `sub` verificado en el alta y no cambia en PATCH. Publicados y archivados
conservan 409 al intentar editar. Publicar, archivar o cambiar audiencia requieren
`tickets:atender` + `tickets:escalar` + `tickets:resolver`. La audiencia se comprueba sobre
los datos validados; PATCH conserva el bloqueo de fila y la transacción.

Soluciones, usos y votos exigen artículos publicados accesibles en cada llamada;
ser editor no permite interactuar con borradores ni datos ajenos. Uso y voto toman
actor/empresa del principal validado, incluso admin. Eventos cumple la misma
política N1; no se acepta delegación desde campos del cliente. No se consulta la
BD de Accesos ni se validan IDs externos remotamente.

## Firma, errores y configuración

`AccessAuthentication` valida RS256/JWKS, kid, firma, emisor, tiempos, token access,
empresa, UUID sub y catálogos de rol/permisos de Accesos. El catálogo admite los
seis permisos actuales; `rol` se valida y audita, pero no decide autorización. La sesión del admin no
autentica la API. HS256 corresponde al contrato histórico v0 de Accesos.
401 identifica token inválido, ausente, expirado o empresa ajena; conserva el
challenge Bearer. 403 deniega operación; 404 oculta recursos no visibles; las
validaciones y conflictos 409 existentes permanecen. JWKS indisponible sin clave
utilizable devuelve 503/identidad_no_disponible. Un kid desconocido con documento
válido devuelve 401; la caché vigente permite usar claves conocidas y el fallo de
red no prolonga su vida ni evita la limitación de refrescos.

La configuración exige JWKS_URL, JWT_ISSUER y EMPRESA_ID, además de PostgreSQL y
Django. Se admite el `.env` privado junto a manage.py mediante django-environ,
con prioridad del entorno ya inyectado; consultar [dotenv](dotenv.md). No se
versiona, imprime ni incorpora al contexto de build o imagen. `.env.example`
contiene nombres vacíos/comentarios. Ningún consumidor guarda la clave privada
de Accesos: solo valida sus claves públicas. No existen defaults secretos ni se
crean credenciales o valores ficticios para ejecutar esta contribución.

## Auditoría y evidencia

Las escrituras autorizadas registran actor, operación y recurso con `on_commit`,
después de confirmar la transacción. No registran cuerpos, JWT, claves, DSN ni
credenciales. Los reintentos autorizados pueden registrar la operación aunque no
creen otra fila. Las denegaciones no generan un evento de escritura autorizada.

Los positivos HTTP usan JWT RSA firmados con clave efímera y JWKS público
controlado, política productiva y PostgreSQL aislado. Los negativos de tablas
malformadas verifican denegación; no son bypass positivos. Las pruebas del helper de métricas y las de su API HTTP se distinguen de la
evidencia de autorización. No se atribuye a
estos ensayos autenticación remota con Accesos, UI, Jenkins ni despliegue.

Las health públicas no validan JWT ni consultan JWKS; readiness comprueba BD.
Los estados `x-implementation-status: implementada-acceso-denegado-sin-matriz`
que permanezcan en el esquema describen el corte histórico anterior. No prueban
el estado operativo de un entorno ni sustituyen la revisión de esta contribución.
