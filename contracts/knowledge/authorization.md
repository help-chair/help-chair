# Autorización de Problems y Knowledge — #255

## Estado y alcance

Esta revisión del 6 de diciembre de 2026 adapta la matriz de Pablo al sexto
permiso de Accesos, `tickets:resolver`, integrado en PR527. Los PR536 (Problems)
y PR537 (Knowledge) implementan esta revisión y están pendientes de integración.
No acredita despliegue ni aceptación de todos los consumidores. Las referencias
a roles de las tablas anteriores se sustituyen por capacidades firmadas;
responsabilidad, autoría, empresa y reglas de negocio permanecen.

## Identidad y condiciones comunes

El catálogo vigente contiene `tickets:ver`, `tickets:atender`, `tickets:escalar`,
`tickets:resolver`, `empresa:configurar` y `usuarios:administrar`. Accesos asigna
resolver a agente_n2 y administrador; no a agente_n1, usuario_final ni Eventos.
El rol se valida y puede mostrarse/auditarse, pero su etiqueta no autoriza.
`usuarios:administrar` no concede operaciones de Problems/KB.

Cada fila exige TODOS sus permisos y las condiciones del objeto. El servidor
verifica RS256/JWKS, emisor, tiempos, token access, `sub`, empresa y tipos de
claims. Solo utiliza el JWKS configurado del stack. La empresa debe coincidir
con EMPRESA_ID; el cliente no la selecciona por cuerpo, query ni cabeceras.
Actor y autor proceden del `sub` verificado, nunca del cuerpo. Las referencias
externas son identificadores, sin importar código o consultar bases ajenas.

Un token anterior no adquiere resolver al integrar código: el catálogo del
entorno debe estar actualizado y emitir un token nuevo por login/refresh.
Mientras no tenga el permiso, la identidad puede ser válida y la operación
senior responde403. No se concede un permiso por el nombre del rol como atajo.

La cuenta técnica de Eventos conserva los permisos N1 y sus restricciones;
no publica conocimiento ni resuelve problemas por llamarse servicio. No existe
delegación mediante IDs del cliente. Las soluciones para usuario final conservan
su audiencia empresa; transportar la solicitud no amplía la visibilidad.

## Problems

Capacidad de soporte significa poseer al menos uno de `tickets:atender`,
`tickets:escalar`, `tickets:resolver` o `empresa:configurar`. La lectura exige
además `tickets:ver`; el usuario final con solo ver sigue sin acceso al módulo.

| Operación existente | Permisos requeridos | Condición adicional |
| --- | --- | --- |
| Listar/consultar problemas, incidentes vinculados y errores conocidos | ver + capacidad de soporte | Recursos del stack |
| Crear problema o vincular incidente | escalar | Reglas de alta y vínculo intactas |
| Editar problema, cambiar estado o desvincular incidente | atender + resolver | Problema propio; configurar permite actuar sobre otro responsable |
| Crear/editar error conocido | atender + resolver | Comprobar el problema padre con la misma regla de responsabilidad |
| Tomar un problema libre por PATCH | atender + resolver | Solo asignado_a_id igual al sub; comprobación y escritura atómicas |
| Cambiar asignación por PATCH | empresa:configurar | Si modifica además contenido, requiere atender + resolver |

En la tabla, ver/atender/escalar/resolver representan sus nombres `tickets:*`
completos. Configurar no sustituye los permisos técnicos de edición/transición.
Crear sigue exigiendo escalar: sin resolver ni configurar, el alta es manual,
en estado registrado, sin causa confirmada ni responsable. Con resolver se
permite dejarlo libre o asignarlo al propio sub; asignar a otra persona requiere
empresa:configurar. Se conservan las validaciones y reglas generales del alta.

Sin capacidad de configuración no se reasigna a otra persona ni se libera un
problema ya asignado. La toma de uno libre exige un PATCH exclusivo; no permite
tomar y editar simultáneamente. Dos tomas concurrentes tienen un solo ganador.
El contenido exige responsabilidad propia salvo capacidad administrativa, siempre
bajo bloqueo. Errores conocidos bloquean padre antes que hijo. La protección de
evidencia, causas requeridas, transiciones, 409 y auditoría permanecen intactos.

## Knowledge

| Operación existente | Permisos requeridos | Estado, audiencia y propiedad |
| --- | --- | --- |
| Lectura/lista/búsqueda | tickets:ver | Publicados empresa |
| Lectura/lista/búsqueda de soporte | ver + atender | Publicados empresa/soporte y borradores propios |
| Alcance senior de lectura/lista/búsqueda | ver + atender + resolver | Todos los estados y ambas audiencias, dentro del stack |
| Crear artículo | tickets:atender | Borrador soporte; autor igual al sub |
| Editar borrador propio | tickets:atender | Autor inmutable; no cambia audiencia sin capacidad editorial |
| Editar borrador ajeno | atender + resolver | Solo borrador; autor inmutable |
| Publicar o archivar | atender + escalar + resolver | Validaciones y estados editoriales existentes |
| Elegir audiencia empresa en alta o cambiar audiencia | atender + escalar + resolver | PATCH solo sobre borrador |
| Consultar soluciones | tickets:ver | Solo publicados accesibles |
| Registrar uso o valoración | tickets:ver | Publicado accesible e interacción propia del actor/empresa |
| Consultar métricas agregadas (#266, v1.1.0) | ver + atender + resolver | Mismos filtros/agregados de PR528, sin IDs o fechas individuales |

La abreviatura de permisos `tickets:*` se aplica también aquí. Métricas no exige
escalar. Tener empresa:configurar o usuarios:administrar no concede edición,
publicación, visibilidad senior o métricas sin sus permisos correspondientes.

Soporte sin resolver conserva sus borradores propios; con resolver amplía el
alcance senior. PATCH sobre publicado/archivado mantiene409 después de autorizar;
no publica implícitamente ni cambia autor. Audiencia inicial soporte no requiere
escalar. Para audiencia empresa, publicación o archivo se exigen los tres
permisos editoriales, sin inferirlos de una etiqueta N2/administrador.

La visibilidad se aplica ANTES de contar, paginar, buscar, ordenar o consultar
soluciones/métricas. Un filtro no amplía el conjunto autorizado. Soluciones,
usos y valoraciones siguen exigiendo publicado accesible en cada llamada;
ser editor no permite interactuar con borradores ni valorar usos ajenos, incluso
con permisos administrativos. Deduplicación y reintentos permanecen intactos.

## Errores y ausencia de filtraciones

| HTTP | Condición |
| --- | --- |
| 401 | Token ausente, inválido, expirado o de otra empresa; conservar `WWW-Authenticate: Bearer` |
| 403 | Identidad válida sin permisos/autorización para la operación |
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
ejemplo; esta matriz exige todos los permisos de cada fila y las condiciones del objeto.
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

Los PR de servicio prueban permisos independientemente de la etiqueta de rol, empresa ajena,
propiedad y carreras de asignación/editoriales, filtrado previo a conteos y
páginas, interacciones propias, 401/403/404/409/503 y ausencia de mutación al
denegar. Frontend deberá reflejar esta matriz sin sustituir controles del
servidor. Las verificaciones contractuales solo acreditan documentación y
estructura: no sustituyen JWT real, PostgreSQL, integración ni despliegue.

### Adaptación a tickets:resolver — 6 de diciembre de 2026

- [PR536](https://github.com/help-chair/help-chair/pull/536), Problems: catálogo JWT
  de seis permisos y política por capacidades/objeto. 512 regresiones locales
  PostgreSQL correctas, cobertura70.09%, lint y hooks.
- [PR537](https://github.com/help-chair/help-chair/pull/537), Knowledge: catálogo,
  visibilidad y guardas editoriales/métricas. Selección indispensable:6 casos de
  identidad y80 HTTP correctos, sin cobertura global; configuración sin cambios.
- Ambos usan claves efímeras/JWKS controlado en esas pruebas. No se atribuye
  autenticación remota, Jenkins o despliegue. Son snapshots distintos de la
  evidencia histórica siguiente y sus cantidades no deben sumarse como una suite.
- La fuente normativa del permiso es [Accesos/PR527](https://github.com/help-chair/help-chair/pull/527)
  y su catálogo vigente. Se conserva ese servicio sin modificaciones.
- [PR539](https://github.com/help-chair/help-chair/pull/539) adapta solo las guardas
  propias de Problems aportadas en PR482, sin modificar tipos globales de Accesos.
- Recorrido combinado local con Accesos sin modificar:18 comprobaciones HTTP
  correctas, seis logins y operaciones positivas/negativas con JWT reales del
  emisor local. N1/Eventos no obtienen resolver; N2/administrador sí. Se conserva
  responsabilidad, edición editorial y visibilidad del lector. No se probó Gateway:
  Accesos usa su modo local documentado de dominios del stack.
- Falta revisión/integración de la matriz y PR536/537/539. Estos resultados no
  acreditan testing remoto ni Jenkins. Los recursos y secretos efímeros se retiraron.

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
