# access/v1.0.0

Primera versión estable del servicio de Accesos de Help Chair. Cubre identidad,
autenticación, autorización por permisos y los eventos de seguridad que consume Eventos.

## Qué entrega

**Identidad y cuentas.** El usuario se identifica por correo (`AUTH_USER_MODEL =
"core.Usuario"` con `USERNAME_FIELD = "correo"`) y tiene cuatro estados: `activo`,
`invitado`, `bloqueado` y `suspendido`. Solo un usuario `activo` obtiene token. Alta del
administrador inicial por endpoint interno, invitación de usuarios por correo y activación
con enlace de un solo uso que expira en 72 horas.

**Autenticación.** Inicio de sesión, refresco y cierre de sesión con revocación del token
de refresco. El token se firma con **RS256** y la clave pública se publica en
`/.well-known/jwks.json`, con el `kid` como huella RFC 7638. La llave privada no sale del
servicio.

**Autorización.** Cuatro roles fijos y seis permisos. Los consumidores preguntan por
permiso y no por rol, por eso el token lleva la lista `permisos`. En esta versión se agrega
`tickets:resolver`, que es lo único que separa a `agente_n2` de `agente_n1`.

**Bloqueo por intentos fallidos.** Tres intentos fallidos bloquean la cuenta, y sigue
bloqueada hasta que un administrador la libera. No es bloqueo por tiempo.

**Eventos de seguridad.** Bandeja de salida: el evento se escribe en la misma transacción
que lo provoca y un publicador aparte lo manda al broker, marcándolo solo cuando el
servidor confirma. Los mensajes llevan `Nats-Msg-Id` con el id del mensaje para que
JetStream deduplique. Verificado de punta a punta contra Eventos.

**Multiempresa.** La empresa es configuración (`EMPRESA_ID`) y viaja como claim del token.
Cada empresa corre su propio stack con su propia base.

## Contrato

`contracts/access/openapi.yaml` declara **16 operaciones** bajo `/api/access/v1/`, y las 16
responden. El cuerpo de la API va en español (`acceso`, `refresco`, `token_tipo`,
`expira_en`, `correo`), las listas van envueltas en `{resultados: [...]}` y los errores
siempre son `{codigo, detalle, campos?}`.

Hay una herramienta, `tools/reconcilia_contrato.py`, que falla si el código sirve algo que
el contrato no declara.

## Calidad

- **201 pruebas**, cobertura **96.47%**, con un piso de 95% que revienta la corrida si baja.
- `ruff check` y `ruff format` limpios.
- Auditoría de seguridad con ZAP, Trivy y pip-audit.
- Guion de aceptación con diez casos en
  [`docs/reports/uat-access.md`](../../../docs/reports/uat-access.md).

## Para quien integra

Todo lo que hace falta para validar el token está en
[`docs/validar-el-token.md`](validar-el-token.md): basta la URL del JWKS, no hace falta
configuración de Accesos.

Las decisiones de diseño y por qué se tomaron están en
[`docs/ADR-198-ACCESOS.md`](ADR-198-ACCESOS.md).

## Limitaciones conocidas

- **El único administrador bloqueado no tiene quien lo desbloquee.** Si una empresa tiene un
  solo administrador y su cuenta se bloquea, hay que entrar a la base de datos. Para la demo
  conviene tener una segunda cuenta de administrador.
- **El publicador usa `publish` y no `js.publish`.** Confirma que el servidor recibió el
  mensaje, pero no que quedó almacenado en el stream. Si el publicador corre antes de que el
  consumidor de Eventos haya creado el stream `ACCESS`, ese pase se pierde en silencio.
- **Los límites de uso (429) están declarados en el contrato y no se aplican todavía.**
- **El SSO con Google queda fuera**, marcado como mejora opcional en el ROADMAP. Nada del
  diseño lo impide después: sería un proveedor más que termina emitiendo el mismo token.
