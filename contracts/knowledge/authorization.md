# Autorización de Problems y Knowledge — #255

## Estado y alcance

Pablo adoptó esta matriz para ambos servicios. Es la fuente normativa única de
autorización del módulo; su implementación se entrega en una serie de PR de
contratos, Problems, Knowledge y Frontend. Las contribuciones y sus verificaciones
locales se identifican al final. Su publicación no acredita integración, despliegue
ni aceptación de todos los consumidores; el runtime de cada entorno depende del
código y configuración que efectivamente ejecute.
Los estados `x-implementation-status` del YAML describen su evidencia histórica;
`x-authorization-status` distingue la adopción de esta política de su ejecución.

La matriz reutiliza rutas, DTO, estados y versiones existentes. No crea scopes,
roles, endpoints, campos, migraciones ni acceso a bases de datos ajenas. Se
mantienen todas las validaciones de negocio, conflictos, idempotencia y bloqueos.

## Identidad y condiciones comunes

Los cuatro roles de Accesos se conservan: `usuario_final`, `agente_n1`,
`agente_n2`, `administrador`. Sus cinco scopes son `tickets:ver`,
`tickets:atender`, `tickets:escalar`, `empresa:configurar` y
`usuarios:administrar`. Este último no concede operaciones del módulo.
No se deriva autorización solo del nombre del rol ni solo de poseer un scope:
se exige conjuntamente rol firmado, scopes requeridos, empresa del stack y
condiciones del objeto. El administrador también debe cumplir sus scopes.

El servidor verifica JWT de Accesos con firma RS256/JWKS, emisor, expiración,
identidad `sub`, rol, permisos y empresa. La empresa debe coincidir con el stack;
el cliente no puede seleccionarla por cuerpo, query ni cabecera arbitraria.
Actor, autor y propietario de interacciones proceden del `sub` verificado,
nunca del cuerpo. Las referencias externas se conservan por ID, sin consultar
la BD ajena ni validar remotamente usuarios o incidentes.

La cuenta técnica de Eventos opera como `agente_n1` y cumple exactamente los
mismos scopes y restricciones; llamarse servicio no amplía permisos ni permite
suplantar a un usuario. No existe delegación aceptada mediante IDs enviados por
cliente. Las consultas de soluciones destinadas a un usuario final conservan
su audiencia empresa; el transporte por Eventos no amplía su visibilidad.

## Problems

En esta tabla N1/N2/admin significan los roles firmados `agente_n1`,
`agente_n2` y `administrador`; todos los permisos exigen la misma empresa.

| Operación existente | Roles | Scopes | Condición adicional |
| --- | --- | --- | --- |
| Listar/consultar problemas, incidentes vinculados y errores conocidos | N1, N2, admin | `tickets:ver` | Solo recursos del stack |
| Crear problema | N1, N2, admin | `tickets:escalar` | Reglas de alta indicadas abajo |
| Vincular incidente | N1, N2, admin | `tickets:escalar` | Problema del stack; validaciones de vínculo intactas |
| Editar problema, cambiar estado, desvincular incidente | N2, admin | `tickets:atender` | N2: problema asignado a su `sub`; admin: cualquier problema del stack |
| Crear/editar error conocido | N2, admin | `tickets:atender` | N2: problema padre asignado a su `sub`; admin: cualquiera del stack |
| Tomar un problema libre por PATCH | N2 | `tickets:atender` | Únicamente `asignado_a_id` igual a su `sub`, comprobación y escritura atómicas |
| Cambiar asignación por PATCH | admin | `empresa:configurar` | Si modifica además otros campos, requiere también `tickets:atender` |

N1 solo crea el problema inicial manual en estado `registrado`, sin causa
confirmada ni responsable. `causa_raiz` y `asignado_a_id` pueden omitirse o ser
cadenas vacías; no acepta valores no vacíos. Título, descripción y prioridad
deben satisfacer las validaciones existentes. La cuenta técnica de Eventos
tampoco puede enviar un responsable o una causa confirmada en esta alta.
N2 puede crear con asignación vacía o a su propio `sub`, nunca a otra persona.
Las reglas generales de alta y el DTO existente se conservan para admin.
Si admin asigna un responsable no vacío durante el alta, también requiere
`empresa:configurar`, además de `tickets:escalar` para crear.

N2 no puede reasignar a otra persona ni desasignarse. Tomar un problema libre
es la única excepción al requisito de asignación previa para editar y su PATCH
no puede mezclar otros campos. Dos tomas concurrentes no pueden apropiarse del
mismo problema. Las demás escrituras deben verificar la asignación dentro de la
operación protegida frente a carreras con una reasignación administrativa.
El administrador puede asignar, reasignar o liberar con `empresa:configurar`;
una modificación exclusiva de asignación no exige `tickets:atender`.

En errores conocidos el control se aplica al problema padre local, también al
crear: no basta conocer su ID. N1 no edita, cambia estados, desvincula ni escribe
errores conocidos. `usuario_final` no tiene acceso a Problems. La causa requerida
por transición, restricciones de cierre y el 409 de vínculo protegido permanecen.

## Knowledge

| Operación existente | Roles | Scopes | Estado, audiencia y propiedad |
| --- | --- | --- | --- |
| Lectura/lista/búsqueda | Todos | `tickets:ver` | Usuario final: solo publicados de audiencia empresa |
| Lectura/lista/búsqueda de soporte | N1, N2, admin | `tickets:ver` + `tickets:atender` | Publicados empresa y soporte; N1 también sus propios borradores; N2/admin todos los estados |
| Crear artículo | N1, N2, admin | `tickets:atender` | Borrador; autor igual al `sub`; N1 solo audiencia inicial soporte |
| Editar artículo por PATCH | N1, N2, admin | `tickets:atender` | Solo borrador; N1 solo propio sin cambiar audiencia; N2/admin cualquiera sin cambiar autor |
| Publicar/archivar | N2, admin | `tickets:atender` + `tickets:escalar` | Estado y validaciones editoriales existentes |
| Cambiar audiencia en alta/PATCH | N2, admin | `tickets:atender` + `tickets:escalar` | PATCH solo sobre borrador; autor inmutable |
| Consultar soluciones | Todos | `tickets:ver` | Solo publicados accesibles; para usuario final solo empresa |
| Registrar uso o valoración | Todos | `tickets:ver` | Solo publicado accesible e interacción propia del actor/empresa |
| Consultar métricas agregadas (#266, v1.1.0) | N2, admin | `tickets:ver` + `tickets:atender` | Solo artículos visibles; conteos sin identidades ni fechas individuales |

N1/N2/admin que solo poseen `tickets:ver` tienen el alcance lector de publicados
empresa; acceder a audiencia soporte exige además `tickets:atender`. En listas,
detalle y búsqueda, N2/admin con ambos scopes pueden consultar todos los estados
y ambas audiencias; N1 añade únicamente sus propios borradores. No pueden editar
publicados ni archivados mediante PATCH: el estado incompatible conserva 409.
Crear soporte no exige `tickets:escalar`; elegir audiencia empresa o cambiar
audiencia requiere los dos scopes editoriales y N2/admin. N1 no puede convertir
su borrador en audiencia empresa ni publicar/archivar.

El servidor aplica la visibilidad antes de calcular conteos, paginar, buscar,
ordenar resultados o consultar soluciones. Un filtro solicitado no amplía el
conjunto autorizado. Soluciones, usos y valoraciones exigen artículo publicado
en cada llamada aunque el actor tenga acceso editorial a borradores/archivados.
Incluso admin registra usos y votos únicamente sobre interacciones propias;
no administra las de otro usuario. La deduplicación, el booleano estricto y la
semántica de reintentos existentes se conservan. La identidad de servicio no
habilita valoraciones en nombre de personas ni delegación implícita.

## Errores y ausencia de filtraciones

| HTTP | Condición |
| --- | --- |
| 401 | Token ausente, inválido, expirado o de otra empresa; conservar `WWW-Authenticate: Bearer` |
| 403 | Identidad válida sin rol/scope/autorización para la operación |
| 404 | Recurso inexistente o no visible; sin revelar existencia de artículo, uso o vínculo ajeno |
| 409 | Conflicto de negocio/estado existente, después de autorizar la operación |
| 503 | Identidad no comprobable por fallo de JWKS sin claves vigentes utilizables o configuración no disponible |

No convertir indisponibilidad en una lista vacía, aceptar tokens sin verificar
ni permitir que admin omita controles. Las health públicas no dan acceso al
dominio. Las respuestas y logs no exponen credenciales ni datos de otro actor.

## Trazabilidad y verificación pendiente

### Fuentes de identidad vigentes

[llaves.py](../../services/access/config/llaves.py) y
[settings.py](../../services/access/config/settings.py) de Accesos fijan RS256,
`kid`, emisor y `sub`; su [guía de validación](../../services/access/docs/validar-el-token.md)
describe el consumo sin consultar una BD de usuarios ajena. Prevalecen para la
firma actual frente a las menciones HS256/fase futura del
[OpenAPI de Accesos](../access/openapi.yaml), que requieren actualización de su
equipo. Esta contribución documenta la discrepancia sin editar esos archivos.

La recomendación genérica de esa guía de comprobar cualquier permiso sirve como
ejemplo; esta matriz adoptada exige todos los scopes de cada fila, rol y objeto.
No se copia su helper de disyunción ni se inventan scopes. Los consumidores usan
su validador stateless propio, sin modelo local de usuarios ni imports de Accesos.
El JWKS proviene únicamente de la URL configurada del stack: timeout de 3 segundos,
caché de claves públicas de 300 segundos y límite de refresco de 10 segundos.
No sigue redirecciones ni URLs del JWT. Fallar no extiende la vigencia de la caché.

[PR315](https://github.com/help-chair/help-chair/pull/315) aporta identidad de KB,
[PR381](https://github.com/help-chair/help-chair/pull/381) el validador canónico y
[PR392](https://github.com/help-chair/help-chair/pull/392) su activación en
Problems: los tres ya están integrados. Eso no demuestra que esta nueva matriz
esté ejecutándose. La mención HS256 en el contrato histórico de Accesos describe
su v0; la verificación actual de ambos servicios es RS256/JWKS. Este documento
no modifica el contrato ni la configuración de Accesos.

La configuración local admite `.env` privado según la preferencia vigente de
Pablo, excluido de Git, imágenes, contexto de build, logs y evidencia. No contiene
claves privadas de Accesos ni defaults secretos. Este contrato no crea archivos
de runtime ni valores ficticios y no necesita cargar secretos para validarse.

Los PR de servicio deberán probar roles y scopes combinados, empresa ajena,
propiedad y carreras de asignación/editoriales, filtrado previo a conteos y
páginas, interacciones propias, 401/403/404/409/503 y ausencia de mutación al
denegar. Frontend deberá reflejar esta matriz sin sustituir controles del
servidor. Las verificaciones contractuales solo acreditan documentación y
estructura: no sustituyen JWT real, PostgreSQL, integración ni despliegue.

### Contribuciones verificadas localmente — 4 de diciembre de 2026

| Entrega | Evidencia y alcance |
| --- | --- |
| [Problems #478](https://github.com/help-chair/help-chair/pull/478), `6c270fb` | JWT/empresa/scopes, operaciones, propiedad y carrera entre dos N2; lint y hooks. 23 comprobaciones HTTP con Accesos real, incluido cambio de responsable y rechazo del anterior. |
| [Knowledge #479](https://github.com/help-chair/help-chair/pull/479), `34dcdc9` | 417 casos únicos de los grupos críticos, incluidos JWT/JWKS, visibilidad, conflictos y concurrencia; los helpers sintéticos de métricas no habilitan esa operación. 33 comprobaciones HTTP con Accesos real, incluida valoración propia y denegación a admin sobre uso ajeno. |
| [Frontend #482](https://github.com/help-chair/help-chair/pull/482), `bbfc7f4` | Suite global de 270 casos y dos regresiones adicionales de operación pendiente (24 casos del archivo de Problemas); formato/lint/types/build/hooks. 11 comprobaciones de navegador sobre build y APIs reales, con anchuras 375/768/1280. |

El laboratorio usa procesos independientes y PostgreSQL propio por servicio;
Accesos conserva exclusivamente su clave privada. En navegador se inyectó un
único 401 para disparar una renovación real tras reducir el rol; los JWT y las
respuestas de negocio procedieron de los servicios reales. Las pruebas negativas
de firma/rotación/fallo JWKS usan claves efímeras y transporte controlado y se
distinguen de ese recorrido HTTP. Sin secretos, capturas o trazas en la evidencia.

Orden de integración: este contrato, los dos backends y después Frontend. Faltan
revisión de CODEOWNERS/consumidores, integración de los PR y verificación en el
entorno acordado; no se cierra #255 por estas pruebas locales ni se acredita
Jenkins o un despliegue de testing. Los estados históricos del YAML no equivalen
al estado operativo de un entorno.
