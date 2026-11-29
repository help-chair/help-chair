# Activación de identidad y autorización cerrada

El proceso exige JWKS_URL, JWT_ISSUER y EMPRESA_ID además de la configuración
PostgreSQL y Django. Solo lee el entorno real del proceso; no crea, copia ni carga
.env. .env.example conserva únicamente nombres con asignaciones vacías. Compose
reenvía variables por nombre; nunca suministrar secretos en Dockerfile o build ARG.
JWKS_URL debe ser una URL confiable HTTP/HTTPS terminada en /.well-known/jwks.json,
sin credenciales, query o fragmento. El operador fija esa URL; el token no elige
URL ni claves. En producción debe protegerse el transporte y restringirse el
origen a Accesos conforme a la infraestructura acordada.

AccessAuthentication valida RS256, kid, firma, issuer, tiempos, tipo access,
empresa, UUID sub y catálogos de roles/permisos existentes. No consulta bases
ajenas, no implementa login y no usa la sesión staff del admin para la API.
Sin credencial válida responde 401 con WWW-Authenticate: Bearer; con identidad
válida pero sin autorización responde 403/no_permitido. El handler común conserva
los cuerpos de validación, conflictos y errores de BD integrados por el CRUD.

OPERATION_PERMISSIONS y ARTICLE_SCOPES contienen None en producción: no existe una
matriz de dominio acordada y este incremento no la inventa. Ningún rol, incluido
administrador, concede acceso implícito. Operaciones o asociaciones desconocidas,
vacías o con valores no reconocidos se deniegan. Para operaciones autorizadas por
una asociación revisada, empresa solo ve publicado+empresa; soporte puede acceder
al alcance editorial. Crear o editar exige explícitamente audiencia soporte.
La audiencia se aplica antes de filtros, conteos, paginación y consulta de objetos;
lo ajeno al alcance devuelve 404. El autor de un borrador nuevo procede del sub
validado y nunca del cuerpo. PATCH conserva la autoría anterior.

Las pruebas positivas declaran únicamente asociaciones de ensayo de permisos
existentes de Accesos y audiencias explícitas. Usan tokens firmados con RSA privada
efímera en memoria, verificación real y JWKS público sintético en el transporte
simulado; no sustituyen permisos por True ni omiten las guardas. Esas asociaciones
no acreditan una política aprobada. El contexto de prueba settings.ACCESS_IDENTITY
se inyecta solo en fixtures; el arranque real sigue exigiendo entorno explícito.

Health live/ready siguen siendo vistas Django públicas, incluso con un Bearer
inválido, sin consultas JWKS; readiness comprueba únicamente PostgreSQL. Los verbos
no enrutados conservan 405 tras autenticación, sin conceder permiso a operaciones
desconocidas. El esquema runtime declara Bearer y 401/403 sin modificar el contrato
canónico. No se habilita búsqueda HTTP, soluciones, publicación, usos o valoración.
Este es un incremento parcial de #255, no aprobación de consumidores ni prueba de
Accesos remoto, Jenkins, despliegue o UAT.

## Integración operativa pendiente

Este cambio cubre el Compose propio del servicio. El Compose global de Plataforma
no reenvía todavía los tres nombres de identidad a Knowledge; requiere una
contribución separada y revisión de sus responsables. No se acredita que todo el
stack local arranque con este incremento. El runner común de CI también debe
inyectar configuración de identidad de ensayo explícita y efímera antes de probar
Knowledge, sin heredar secretos del operador ni volcar el entorno.
El contrato canónico de GET detalle aún omite 403. El esquema runtime lo declara
porque una identidad válida sin permiso de operación recibe 403 antes de buscar
el objeto; una identidad autorizada que pide un artículo fuera de su audiencia
recibe 404. La conciliación del contrato requiere revisión separada.
