# UAT de Accesos

## Alcance y preparación

Este guion valida la activación de cuenta y la entrada al sistema de `services/access`:
enlace de activación válido, expirado y ya usado, inicio de sesión, contraseña incorrecta,
bloqueo por intentos fallidos y desbloqueo por un administrador. Las rutas, los códigos HTTP
y los códigos de error usados aquí corresponden a `contracts/access/openapi.yaml`.

La ejecución externa sigue pendiente: no se registran resultados como aprobados sin que una
persona ajena al equipo ejecute los casos en un entorno disponible. Al terminar, completar la
ficha de cada caso y la tabla de registro al final del documento. Los defectos observados se
abren como issues independientes y se enlazan desde la fila correspondiente.

### Requisitos previos

1. Usar una base de datos de demo o testing, nunca producción.
2. Desde `services/access`, preparar el servicio:

   ```bash
   make migrate
   make seed
   make run
   ```

   `make seed` carga el catálogo de roles. Sin él, el alta del administrador responde `503`
   con `catalogo_incompleto` y todos los casos quedan bloqueados.

3. En otra terminal, definir:

   ```bash
   export BASE_URL=http://localhost:8002/api/access/v1
   export INTERNO=http://localhost:8002/internal/v1
   export PROVISIONER_TOKEN='<el mismo valor que tiene el servicio en su .env>'
   export RUN_ID='uat-2026-12-06-01'
   ```

4. **Bajar el umbral de bloqueo no está permitido en esta corrida.** Los casos UAT-07 y
   UAT-08 dependen de que `INTENTOS_ANTES_DE_BLOQUEAR` valga 3, que es el valor por omisión.
   Si el entorno lo trae cambiado, anotarlo en la tabla de registro.

5. Conservar el cuerpo y el código HTTP de cada respuesta como evidencia. Los tokens de
   activación son de un solo uso y expiran en 72 h: si un caso se repite, emitir un token
   nuevo y anotar un `RUN_ID` distinto.

En todos los casos, usar:

```bash
curl --silent --show-error --include
```

### Cómo conseguir un enlace de activación

El administrador inicial se da de alta por el endpoint interno, que responde con el token de
activación. Este paso es la precondición de UAT-01:

```bash
curl --silent --show-error --include \
  --request POST "$INTERNO/bootstrap-admin" \
  --header "Authorization: Bearer $PROVISIONER_TOKEN" \
  --header 'Content-Type: application/json' \
  --data-binary '{"correo":"admin.RUN_ID@empresa-demo.mx","nombre":"Admin UAT"}'
```

La respuesta trae `usuario_id`, `token_activacion` y `expira_en`. El token en claro se
entrega **una sola vez**: guardarlo enseguida en `export TOKEN_ACT='<token_activacion>'`.

Los valores por omisión que dan por supuestos los casos son `INTENTOS_ANTES_DE_BLOQUEAR=3`,
`ACTIVACION_VIGENCIA_HORAS=72` y una longitud mínima de contraseña de 12 caracteres.

---

## Casos

### UAT-01 — Activar con un enlace válido

- **Objetivo:** comprobar que el invitado define su contraseña y queda activo.
- **Precondiciones:** cuenta recién creada por `bootstrap-admin`, en estado `invitado`, con su token sin usar.
- **Entrada:**

  ```json
  {
    "token": "TOKEN_ACT",
    "password": "ClaveDeUat2026!"
  }
  ```

- **Método/ruta:** `POST $BASE_URL/activate`.
- **HTTP esperado:** `204` sin cuerpo.
- **Resultado esperado:** la cuenta pasa de `invitado` a `activo`. Comprobar enseguida con UAT-05, que debe entregar token.
- **Evidencia:** respuesta del alta con el token, y la respuesta `204`.
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

### UAT-02 — Activar con un enlace expirado

- **Objetivo:** comprobar que un token de más de 72 h no sirve.
- **Precondiciones:** una cuenta `invitado` cuyo token se emitió hace más de 72 h. Para no esperar tres días, adelantar la fecha de emisión en la base, o reducir la vigencia por configuración y dejarlo anotado en la tabla de registro.
- **Entrada:** el mismo cuerpo de UAT-01, con el token caducado.
- **Método/ruta:** `POST $BASE_URL/activate`.
- **HTTP esperado:** `400`.
- **Resultado esperado:** `codigo` igual a `token_invalido`. La cuenta sigue en `invitado` y no obtiene token si intenta entrar.
- **Evidencia:** cuerpo del error y estado de la cuenta después del intento.
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

### UAT-03 — Activar con un enlace ya usado

- **Objetivo:** comprobar que el token es de un solo uso.
- **Precondiciones:** haber completado UAT-01 con ese mismo token.
- **Entrada:** el mismo cuerpo de UAT-01, repetido tal cual.
- **Método/ruta:** `POST $BASE_URL/activate`.
- **HTTP esperado:** `400`.
- **Resultado esperado:** `codigo` igual a `token_invalido`. La contraseña definida en UAT-01 sigue sirviendo; el segundo intento no la cambia.
- **Nota para quien ejecuta:** los tres fallos de activación —inventado, caducado y ya usado— responden exactamente igual, `400` con `token_invalido`. Es deliberado: distinguirlos le diría a un atacante si un token existió. No reportar como defecto que no se distingan.
- **Evidencia:** cuerpo del error, y un inicio de sesión posterior exitoso con la contraseña de UAT-01.
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

### UAT-04 — Activar con una contraseña que no cumple la política

- **Objetivo:** comprobar que la política mínima de contraseña se aplica al activar.
- **Precondiciones:** una cuenta `invitado` con token sin usar.
- **Entrada:** el cuerpo de UAT-01 con `"password": "corta123"`, de menos de 12 caracteres.
- **Método/ruta:** `POST $BASE_URL/activate`.
- **HTTP esperado:** `400`.
- **Resultado esperado:** el cuerpo trae `campos` con una entrada para `password`, y la cuenta sigue en `invitado`. **El token no se consume**, porque la longitud se valida antes de buscarlo: reintentar con una contraseña de 12 caracteres o más debe funcionar con el mismo token.
- **Evidencia:** cuerpo del error, y la activación posterior exitosa con el mismo token.
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

### UAT-05 — Entrar con credenciales correctas

- **Objetivo:** comprobar que una cuenta activa obtiene sesión.
- **Precondiciones:** UAT-01 completado.
- **Entrada:**

  ```json
  {
    "correo": "admin.RUN_ID@empresa-demo.mx",
    "password": "ClaveDeUat2026!"
  }
  ```

- **Método/ruta:** `POST $BASE_URL/login`.
- **HTTP esperado:** `200`.
- **Resultado esperado:** el cuerpo trae `acceso`, `refresco`, `token_tipo`, `expira_en` y `usuario`, **en español**. Decodificar el `acceso` en jwt.io y comprobar que lleva los claims `sub`, `empresa`, `rol`, `permisos`, `iss`, `iat` y `exp`, y que `permisos` es una lista.
- **Evidencia:** cuerpo de la respuesta y la carga del token decodificado.
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

### UAT-06 — Entrar con la contraseña incorrecta

- **Objetivo:** comprobar la respuesta ante credenciales malas, sin llegar al bloqueo.
- **Precondiciones:** cuenta activa con cero intentos fallidos. Si viene de otro caso, entrar bien una vez antes para reiniciar el contador.
- **Entrada:** el cuerpo de UAT-05 con `"password": "EstaNoEsLaClave1"`.
- **Método/ruta:** `POST $BASE_URL/login`, **una sola vez**.
- **HTTP esperado:** `401`.
- **Resultado esperado:** `codigo` igual a `credenciales_invalidas`. El mensaje no debe revelar si el correo existe. Entrar enseguida con la contraseña correcta debe seguir funcionando.
- **Evidencia:** cuerpo del error y el inicio de sesión correcto posterior.
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

### UAT-07 — La cuenta se bloquea al tercer intento fallido

- **Objetivo:** comprobar el bloqueo por intentos fallidos.
- **Precondiciones:** cuenta activa con cero intentos fallidos.
- **Entrada:** el cuerpo de UAT-06, enviado **tres veces seguidas**.
- **Método/ruta:** `POST $BASE_URL/login`.
- **HTTP esperado:** `401` en los intentos 1 y 2; `423` en el tercero.
- **Resultado esperado:** en el tercero, `codigo` igual a `cuenta_bloqueada`.
- **Evidencia:** los tres cuerpos, en orden, con su código HTTP.
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

### UAT-08 — La cuenta bloqueada no se desbloquea sola

- **Objetivo:** comprobar que el bloqueo **no** es por tiempo.
- **Precondiciones:** UAT-07 completado; la cuenta quedó bloqueada.
- **Entrada:** el cuerpo de UAT-05, con la contraseña **correcta**.
- **Método/ruta:** `POST $BASE_URL/login`, inmediatamente y de nuevo pasados al menos 15 minutos.
- **HTTP esperado:** `423` las dos veces.
- **Resultado esperado:** `codigo` igual a `cuenta_bloqueada` en ambas. La contraseña correcta no levanta el bloqueo, y esperar tampoco: solo lo levanta un administrador.
- **Evidencia:** las dos respuestas con su hora.
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

### UAT-09 — Un administrador desbloquea la cuenta

- **Objetivo:** comprobar el desbloqueo y la vuelta al servicio.
- **Precondiciones:** la cuenta de UAT-07 bloqueada, y **una segunda cuenta de administrador activa** con su token. Obtener el `id` de la cuenta bloqueada con `GET $BASE_URL/usuarios` usando el token del segundo administrador.
- **Entrada:** sin cuerpo.
- **Método/ruta:** `POST $BASE_URL/usuarios/{id}/desbloquear` con `Authorization: Bearer <token del segundo administrador>`.
- **HTTP esperado:** `200`.
- **Resultado esperado:** el cuerpo devuelve el usuario con estado `activo`. Enseguida, el inicio de sesión de UAT-05 vuelve a responder `200`.
- **Nota para quien ejecuta:** si la cuenta bloqueada es el **único** administrador, nadie puede desbloquearla y hay que entrar a la base de datos. Es una limitación conocida y está documentada en el README del servicio; no reportarla como defecto nuevo.
- **Evidencia:** respuesta del desbloqueo y el inicio de sesión posterior.
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

### UAT-10 — Quien no es administrador no puede desbloquear

- **Objetivo:** comprobar que el desbloqueo exige `usuarios:administrar`.
- **Precondiciones:** una cuenta de agente o usuario final activa, con su token; una cuenta bloqueada.
- **Entrada:** sin cuerpo.
- **Método/ruta:** `POST $BASE_URL/usuarios/{id}/desbloquear`, primero **sin** cabecera de autorización y luego con el token de la cuenta sin permiso.
- **HTTP esperado:** `401` sin token y `403` con el token sin permiso.
- **Resultado esperado:** `codigo` igual a `no_autenticado` y `permiso_denegado` respectivamente. La cuenta sigue bloqueada después de los dos intentos.
- **Evidencia:** los dos cuerpos de error y el estado final de la cuenta.
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

---

## Registro de ejecución externa

Lo llena la persona ajena al equipo que ejecute el guion. Mientras esta tabla diga
«Pendiente», el #200 no está cerrado.

| Fecha/hora | Ejecutor externo (nombre/equipo) | Entorno | Commit/build | Aprobados | Fallidos | Bloqueados | Issues de defectos |
|---|---|---|---|---:|---:|---:|---|
| Pendiente | Pendiente | Pendiente | Pendiente | — | — | — | — |

| Caso | Estado (Pendiente/Aprobado/Fallido/Bloqueado) | Evidencia | Issue de defecto |
|---|---|---|---|
| UAT-01 | Pendiente | — | — |
| UAT-02 | Pendiente | — | — |
| UAT-03 | Pendiente | — | — |
| UAT-04 | Pendiente | — | — |
| UAT-05 | Pendiente | — | — |
| UAT-06 | Pendiente | — | — |
| UAT-07 | Pendiente | — | — |
| UAT-08 | Pendiente | — | — |
| UAT-09 | Pendiente | — | — |
| UAT-10 | Pendiente | — | — |

### Desviaciones del entorno

Anotar aquí cualquier valor que no sea el de omisión y que afecte un caso, por ejemplo un
`INTENTOS_ANTES_DE_BLOQUEAR` distinto de 3 o una vigencia del token de activación menor a
72 h.

| Qué se cambió | Valor usado | Casos afectados |
|---|---|---|
| — | — | — |
