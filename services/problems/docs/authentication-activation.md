# Activación de identidad y autorización de Problems — #255

DRF usa `core.authentication.ProblemsAuthentication` y
`core.permissions.OperationPermission`. Se conserva `core.errors.handle_exception`
y su formato `{codigo, detalle, campos?}`, incluidos validaciones y conflictos409.
No cambia Knowledge, modelos, migraciones, DTO o reglas de transición.

## Dependencia canónica

El validador de JWT pertenece al [PR381](https://github.com/help-chair/help-chair/pull/381),
todavía abierto al preparar esta contribución. No se copia ni reimplementa aquí.
El adaptador lo importa únicamente al recibir una credencial. Su ausencia da503
`identidad_no_disponible`, sin romper el arranque ni permitir acceso al negocio.
Antes de usar la API operativamente se requiere integrar381 y acordar la matriz.
La prueba combinada usa su archivo canónico en copia privada; no acredita integración
del PR, despliegue, Jenkins o comunicación con Accesos real.

`ACCESS_IDENTITY` es un `SimpleLazyObject(identity_config)`: el primer uso fija por
proceso el contexto del entorno. `JWKS_URL`, `JWT_ISSUER` y `EMPRESA_ID` son obligatorias
para autenticar; sus nombres, propósito y formato se documentan en
[configuración de identidad](identity-configuration.md). Si faltan, no hay defaults
ni acceso abierto:503 sanitizado. No se cargan archivos.env ni valores de ejemplo.
SECRET_KEY y PostgreSQL siguen obligatorios para arrancar, incluso en pruebas.
Cambiar el contexto requiere reiniciar el proceso; el cliente no puede elegirlo.

El adaptador delega RS256/kid/firma/claims/empresa al validador y reutiliza
[JWKS](jwks-client.md). `JwksUnavailable`, subtipo de ValueError, conserva la interfaz
del validador publicado. El adaptador reconoce ese marcador interno tras su401 y
lo traduce a503; no revela el contexto de la excepción. Un `kid` desconocido con
JWKS válido sigue siendo401. Una descarga/documento fallido y su ventana de
reintento son503 cuando no existe clave válida utilizable; claves conocidas aún
vigentes mantienen el TTL original. No hay consultas a destinos del JWT.

## Matriz cerrada

Las doce operaciones están declaradas explícitamente en `OPERATION_PERMISSIONS`:
listado, detalle, alta y PATCH de problemas/errores conocidos; transición de estado;
listado, vínculo y desvínculo de incidentes. Todas tienen `None`: sin asociación
operación–permiso acordada, identidad válida recibe403 `sin_permiso`, incluso el
administrador con todos los permisos publicados. Operaciones desconocidas o sin
declaración también se deniegan; permisos por objeto permanecen denegados hasta
acordar visibilidad. No se inventan roles/scopes ni un bypass de desarrollo.

Sin credencial se responde401 `no_autenticado` con desafío Bearer; con credencial
inválida, también401 cuando está disponible el validador. La matriz deniega antes
de consultar/mutar recursos. El esquema runtime declara401/403/503 con Error; el
contrato publicado ya contempla401. Las respuestas403/503 y las asociaciones de
permisos requieren revisión de consumidores; aquí no se modifica el YAML ajeno.

`/health/live` y `/health/ready` son vistas Django públicas: ignoran Bearer inválido
y no configuran identidad, importan el validador ni consultan JWKS. Ready solo
comprueba PostgreSQL propio; admin conserva su autenticación local independiente.

## Pruebas

Las pruebas de activación no usan el fixture `api` y verifican la política real.
Las de integración generan claves RSA/tokens efímeros en memoria y usan el archivo
canónico381 con JWKS simulado y PostgreSQL privado. Sin381, esas pruebas se marcan
explícitamente como pendientes; la comprobación combinada debe ejecutarlas sin skips.
El fixture histórico `api` inyecta una identidad y política **sintéticas exclusivas
del test** para conservar las aserciones CRUD/400/409/405; no demuestra autorización
de dominio ni se carga en producción. No se registran tokens o claves.
