# ADR-198 - Decisiones de diseño del servicio de Accesos

**Área:** Gestión de Accesos (Equipo 2)
**Issue:** #198
**Estado:** Aceptadas e implementadas en `access/v1`

Las cuatro decisiones que explican por qué este servicio está hecho así, con lo que se
consideró y lo que se descartó. Se escriben al cierre del proyecto, pero se tomaron entre
la Fase 1 y la Fase 3; cada una dice cuándo.

Las decisiones de alcance del monorepo viven en [`docs/DECISIONS.md`](../../../docs/DECISIONS.md)
con numeración `D-NN`; aquí solo están las propias de esta carpeta.

---

## 1. La empresa es configuración, no un modelo

**Cuándo:** Fase 1, al escribir el contrato.

### Contexto

Help Chair es multiempresa. Cada empresa que se da de alta necesita sus usuarios, sus
roles y sus tickets, y ninguna debe poder ver los de otra.

### Opciones

| Opción | Cómo se aísla | Costo |
|---|---|---|
| Un modelo `Empresa` y una columna `empresa_id` en cada tabla | Por consulta: toda lectura y escritura tiene que filtrar | Una consulta sin el filtro expone datos de otra empresa, y el error es silencioso |
| Un esquema de PostgreSQL por empresa | Por conexión | Las migraciones hay que correrlas por esquema |
| **Un stack completo por empresa** | Por despliegue | Más recursos: cada empresa levanta sus pods y su base |

### Decisión

Cada empresa corre **su propio stack con su propia base de datos**. La empresa no existe
como modelo: es la variable de entorno `EMPRESA_ID`, que viaja como el claim `empresa` del
token.

### Por qué

El aislamiento deja de depender de que cada programador se acuerde de filtrar. No hay
consulta que pueda cruzar empresas porque no hay datos de otra empresa en la base. En un
proyecto de siete equipos y cinco semanas, eso vale más que los recursos que ahorraríamos
compartiendo una base.

### Consecuencias

- Resolver a qué empresa pertenece un correo **no es trabajo de este servicio**: lo hace el
  gateway de Plataforma, que enruta al stack correcto por subdominio.
- El claim `empresa` sirve para auditar y para que los servicios sepan en qué stack están,
  no para filtrar.
- Dar de alta una empresa es un despliegue, no un `INSERT`. Por eso existe
  `POST /internal/v1/bootstrap-admin`: el aprovisionador necesita crear al primer
  administrador de un stack recién levantado, cuando todavía no hay nadie que pueda
  autenticarse.

---

## 2. Los consumidores preguntan por permiso, no por rol

**Cuándo:** Fase 2, issue #167.

### Contexto

Cinco servicios validan nuestro token y deciden si quien llama puede hacer algo. Hay cuatro
roles fijos: `administrador`, `agente_n2`, `agente_n1` y `usuario_final`.

### Opciones

1. El token lleva el `rol`, y cada servicio decide qué roles valen para cada operación.
2. El token lleva los `permisos` ya resueltos, y cada servicio pregunta por el permiso.

### Decisión

El token lleva **las dos cosas**, pero el contrato y la guía de integración dicen que se
pregunte por `permisos`. Son cinco: `tickets:ver`, `tickets:atender`, `tickets:escalar`,
`empresa:configurar` y `usuarios:administrar`.

### Por qué

Con la primera opción, agregar un rol o mover una atribución obliga a buscar en cinco
repositorios de otros equipos todos los `if rol == ...` y a coordinar cinco PR. Con la
segunda, el cambio se queda en `make seed` de este servicio y los demás no se enteran.

El `rol` sigue en el token porque sirve para mostrarlo en pantalla y para auditar, no para
autorizar.

### Consecuencias

- Los permisos se resuelven al emitir el token, así que un cambio de rol no afecta a los
  tokens ya emitidos: aplica al siguiente refresco, como mucho quince minutos después.
- El catálogo de roles y permisos se carga con `make seed` y es idempotente, porque corre
  en cada arranque del pod.

---

## 3. El usuario se identifica por correo y tiene cuatro estados

**Cuándo:** Fase 1, modelo inicial.

### Decisión

`AUTH_USER_MODEL = "core.Usuario"` con `USERNAME_FIELD = "correo"`. El usuario tiene
exactamente cuatro estados y **solo uno de ellos obtiene token**:

| Estado | Cómo se llega | Puede entrar |
|---|---|---|
| `activo` | Se definió una contraseña | **Sí** |
| `invitado` | Alguien lo creó sin contraseña | No: 403 `cuenta_no_activada` |
| `bloqueado` | Falló la contraseña más veces de las que permite `INTENTOS_ANTES_DE_BLOQUEAR` | No: 423 `cuenta_bloqueada` |
| `suspendido` | Un administrador lo dio de baja | No |

### Por qué el correo y no un nombre de usuario

El alta de una empresa empieza con un correo, la invitación llega por correo y la
recuperación de contraseña también. Un nombre de usuario sería un identificador más que
mantener, sin nada que aporte.

### Por qué el bloqueo no expira solo

Un bloqueo por tiempo se puede esperar: quien intenta adivinar contraseñas vuelve en quince
minutos. El bloqueo que solo levanta un administrador convierte el ataque en un incidente
que alguien tiene que atender, que es justo lo que un help desk sabe hacer.

### Consecuencias

- Hace falta `POST /usuarios/{id}/desbloquear`, y alguien con `usuarios:administrar` tiene
  que estar disponible.
- **El primer administrador de un stack no tiene quién lo desbloquee.** Si se bloquea, hay
  que liberarlo desde la base. Para el entorno de demostración conviene subir
  `INTENTOS_ANTES_DE_BLOQUEAR` o tener una segunda cuenta de administrador.
- Las cuentas de servicio —como la que usa Eventos— se bloquean igual que las de personas.
  Está en discusión exentarlas.

---

## 4. El token se firma con RS256 y la clave pública se publica

**Cuándo:** Fase 3, issue #187. La decisión de alcance correspondiente es la D-29 de
`docs/DECISIONS.md`.

### Contexto

Cinco servicios tienen que validar nuestros tokens sin preguntarnos cada vez.

### Opciones

| Opción | Qué hay que repartir | Qué puede hacer quien lo tenga |
|---|---|---|
| HS256, clave simétrica | La misma clave que firma | Verificar **y fabricar** tokens |
| **RS256, par de llaves** | Solo la pública | Solo verificar |

### Decisión

RS256. La llave privada vive únicamente en este servicio, leída de `JWT_PRIVATE_KEY`. La
pública se publica como JWK en `GET /api/access/v1/.well-known/jwks.json`, sin
autenticación.

Cada llave se identifica con un `kid` que es su huella según el **RFC 7638**, calculada
sobre la propia clave, y los tokens lo llevan en la cabecera.

### Por qué el `kid` es la huella y no un número

Un `kid` calculado desde la clave no hay que coordinarlo ni llevarlo en ningún registro:
dos procesos con la misma clave llegan al mismo `kid` sin hablarse, y al rotar la clave el
`kid` cambia solo. Un contador habría que guardarlo en algún lado y mantenerlo en sincronía
entre réplicas.

### Consecuencias

- Fuera de desarrollo, sin `JWT_PRIVATE_KEY` el servicio **no arranca**. Es deliberado:
  arrancar con una llave generada al vuelo daría una llave distinta por cada worker de
  gunicorn, y los tokens de un worker no los validaría otro.
- En desarrollo la llave se genera una vez en `build/jwt-dev.pem` y se reutiliza, por la
  misma razón.
- Rotar la llave invalida todos los tokens vivos, así que el Secret del clúster se crea
  solo si no existe.
- Los demás equipos no necesitan configuración nuestra: les basta la URL del JWKS. Está
  documentado en [`validar-el-token.md`](validar-el-token.md).

---

## 5. `tickets:resolver` es lo que separa a N1 de N2

**Cuándo:** Fase 5, al revisar la autorización que publicaron Problemas y Base de
Conocimiento.

### Contexto

La decisión 2 de este documento dice que los consumidores preguntan por permiso y no por
rol. Hasta la Fase 5, `agente_n1` y `agente_n2` cargaban exactamente los mismos tres
permisos: `tickets:ver`, `tickets:atender` y `tickets:escalar`. Por permiso eran
indistinguibles.

Eso dejó de ser teórico cuando Problemas y Base de Conocimiento publicaron su matriz de
autorización en [`contracts/knowledge/authorization.md`](../../../contracts/knowledge/authorization.md).
Esa matriz tiene cinco reglas donde N2 puede y N1 no:

| Operación | Scopes que pedía |
|---|---|
| Editar problema, cambiar estado, desvincular incidente | `tickets:atender` |
| Crear o editar un error conocido | `tickets:atender` |
| Tomar un problema libre por PATCH | `tickets:atender` |
| Publicar o archivar un artículo | `tickets:atender` + `tickets:escalar` |
| Cambiar la audiencia de un artículo | `tickets:atender` + `tickets:escalar` |

N1 cumple esos scopes igual que N2, así que para aplicar las cinco reglas los consumidores
no tenían más remedio que mirar el nombre del rol firmado. Es exactamente lo que la
decisión 2 quería evitar, y estaba ocurriendo en producción de su lado.

### Opciones

| Opción | Qué pasa con las cinco reglas | Costo |
|---|---|---|
| Quitarle `tickets:escalar` a N1 | No las resuelve: tres de las cinco solo piden `tickets:atender`, que N1 conserva | Además rompe las reglas de crear problema y vincular incidente, que piden `tickets:escalar` para N1 explícitamente |
| Un sexto permiso que solo tengan N2 y administrador | Las cinco pasan a distinguirse por permiso | El contrato declaraba cinco permisos; pasa a seis |
| Aceptar que son el mismo rol con distinta etiqueta | No las resuelve | Contradice las cinco reglas ya publicadas y la escalación de ITIL |

### Decisión

Se agrega **`tickets:resolver`**, el sexto permiso, y lo cargan `agente_n2` y
`administrador`. `agente_n1` no lo tiene.

Se descartó quitarle `tickets:escalar` a N1 porque la propia matriz de Problemas le exige
ese scope para crear un problema y vincular un incidente: la primera línea escala, y
quitárselo rompería su trabajo sin resolver el empate.

### Consecuencias

- El cambio es aditivo. Los consumidores leen la lista `permisos` del token, así que un
  sexto valor no rompe a nadie que ya valide contra la lista.
- Problemas y Base de Conocimiento pueden cambiar sus cinco reglas de «rol `agente_n2`» a
  «permiso `tickets:resolver`» y dejar de mirar el nombre del rol.
- El nombre vive en el espacio `tickets:` porque la matriz ya modela con scopes
  `tickets:*` tanto las operaciones de problemas como la publicación de conocimiento.

---

## Lo que se descartó

| Qué | Por qué |
|---|---|
| SSO con Google (OIDC) | El ROADMAP lo marca como mejora opcional y era lo primero del recorte. Nada en el diseño lo impide después: sería un proveedor más que termina emitiendo el mismo token. |
| Refresco solo en cookie `httpOnly` | Se implementa en la Fase 4, pero el cuerpo sigue entregando `refresco` para no romper a los clientes de la v1. Quitarlo del cuerpo es cambio de contrato y queda para la v1.1. |
| Límites de uso (429) | El contrato los declara y el servicio todavía no los aplica. |
