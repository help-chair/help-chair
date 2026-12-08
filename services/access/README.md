# services/access

[English below ↓](#english)

> Gestión de Accesos: usuarios, roles, autenticación y eventos de credenciales. / Access Management: users, roles, authentication and credential events.

| | |
|---|---|
| **Equipo / Team** | Gestión de Accesos / Access Management |
| **Práctica ITIL v4 / ITIL v4 practice** | Service Request Mgmt + Information Security Mgmt |
| **Imagen / Image** | `ghcr.io/help-chair/hc-access` |
| **Contratos / Contracts** | `contracts/access/openapi.yaml`, `contracts/messages/access-eventos-seguridad.yaml` |
| **Puerto / Port** | `8002` (BD local en `5442`) |

## Español

### Responsabilidad

**Qué hace esta carpeta:**

- Guarda los usuarios del stack, sus departamentos, sus roles y sus perfiles de permisos.
- Autentica: valida credenciales y emite el token JWT con el que los demás servicios reconocen a quien llama.
- Publica eventos de seguridad (inicios de sesión, bloqueos, cambios de rol) para que Gestión de Eventos los clasifique.

**Qué NO hace:**

- No sabe nada de tickets, incidencias, peticiones ni problemas.
- No lee la base de datos de ningún otro servicio ni expone la suya.
- No resuelve a qué empresa pertenece un usuario: cada empresa tiene su propio stack, y la empresa llega como configuración (`EMPRESA_ID`).

### Stack tecnológico

- Lenguaje / framework: Python 3.12 / Django 5 + Django REST Framework
- Autenticación: `djangorestframework-simplejwt`
- Base de datos: PostgreSQL 16 propia del servicio (SQLite en local si no se define `DATABASE_URL`)
- OpenAPI: `drf-spectacular`

### Ejecución local

```bash
cd services/access
make setup                  # crea .env y el entorno virtual
make migrate                # crea las tablas
make seed                   # carga el catálogo de roles
make test                   # pruebas con cobertura
make run                    # http://localhost:8002
```

Con eso corre sobre SQLite, suficiente para desarrollar y para `make test`. Para trabajar contra PostgreSQL, levanta la base del compose y descomenta `DATABASE_URL` en tu `.env`:

```bash
docker compose -f ../../platform/deploy/local/compose.yaml up -d access-db
make migrate && make run
```

Comprobación rápida:

```bash
curl http://localhost:8002/health/ready
```

### Integración y smoke

`make test` usa SQLite y el cliente de Django: no pasa por HTTP ni por gunicorn. Para probar
el servicio de verdad hay dos cosas más:

```bash
make integracion   # levanta el compose (PostgreSQL + migraciones + seed + gunicorn) en el 8012 y le corre el smoke
make smoke ACCESS_URL=https://empresa-demo.help-chair.duckdns.org   # smoke contra un despliegue ya hecho
```

El smoke vive en `scripts/smoke.py` y solo usa la biblioteca estándar. Comprueba
`/health/ready`, que el JWKS entregue una clave RS256 con `kid`, **que el login responda
401 `credenciales_invalidas`** ante credenciales que no existen, y que las rutas protegidas
pidan token. Con `SMOKE_CORREO` y `SMOKE_PASSWORD` además hace un inicio de sesión real y
pega a `/me`.

Lo del login es el punto: el smoke compartido de la plataforma
(`platform/deploy/smoke-ready.sh`) solo mira `/health/ready` de cada servicio, así que un
login roto pasaría desapercibido. Este falla con salida 1 en ese caso.

`scripts/smoke-k8s.sh` es el envoltorio para Kubernetes, con el mismo patrón que el de
Eventos: espera a los deployments, abre un port-forward y corre el smoke.

### Cobertura

`make test` corre **201 pruebas** y deja la cobertura en **96.47%**. Hay un piso de **95%**
en `pyproject.toml` (`fail_under`), así que la corrida falla si alguien la baja.

Lo que queda sin cubrir es deliberado y son tres cosas:

| Dónde | Qué | Por qué no se prueba aquí |
|---|---|---|
| `publicar_eventos.py` líneas 73-79 | La conexión real con NATS | Necesita un broker levantado; se verifica a mano contra el compose y quedó asentado en el #190 |
| `config/llaves.py` | Las ramas de llave ausente o mal formada en producción | Dependen de variables de entorno que solo existen en el clúster |
| `core/auth.py` líneas 114-120 | Los caminos de error del gateway al resolver la empresa por dominio | Necesitan un gateway que responda 404 o que se caiga; el gateway todavía no existe |
| `seed.py` | Nada: pasó de 0% a cubierto en la Fase 5 | — |

La integración con Eventos no entra en este número porque cruza dos servicios: se
verificó corriendo el consumidor de Eventos contra el broker, y está documentada en el
[#190](https://github.com/help-chair/help-chair/issues/190).

### API

Las dieciséis operaciones de [`contracts/access/openapi.yaml`](../../contracts/access/openapi.yaml) responden. En la tabla, las rutas que empiezan con `/` van bajo el prefijo público `/api/access/v1/`; las sondas y el endpoint interno quedan fuera de él y se escriben completos.

| Método | Ruta | Para qué |
|---|---|---|
| `GET` | `/health/live` | El proceso responde. |
| `GET` | `/health/ready` | El proceso responde y la base es alcanzable. |
| `POST` | `/login` | Valida credenciales y entrega `acceso` y `refresco`. |
| `POST` | `/refresh` | Entrega un `acceso` nuevo a partir de un `refresco` válido, enviado en el cuerpo de la petición. |
| `POST` | `/logout` | Cierra la sesión y revoca el refresco. |
| `POST` | `/activate` | Define la contraseña con el enlace de activación. |
| `GET` | `/me` | Perfil de la sesión, con `permisos` y `onboarding_completed`. |
| `PATCH` | `/me/onboarding` | Marca la configuración inicial como terminada. |
| `GET` `POST` | `/usuarios` | Lista e invita usuarios. |
| `GET` `PATCH` | `/usuarios/{id}` | Consulta, cambia el rol o el departamento, o suspende. |
| `POST` | `/usuarios/{id}/desbloquear` | Reactiva una cuenta bloqueada por intentos fallidos. |
| `GET` | `/roles` | Catálogo de roles con sus permisos. |
| `GET` `POST` | `/departamentos` | Lista y crea departamentos. |
| `GET` | `/.well-known/jwks.json` | Clave pública con la que los demás servicios validan el token. |
| `POST` | `/internal/v1/bootstrap-admin` | Crea al administrador inicial del stack. **No pasa por el ingress**: la llama el aprovisionador con `Authorization: Bearer $PROVISIONER_TOKEN`. |
| `GET` | `/api/docs/` | Documentación navegable (Swagger) generada del código. |

Para leer el contrato sin levantar el servicio: `make contrato` arma una página navegable en `build/contrato.html`.

Ejemplo de inicio de sesión:

```bash
curl -X POST http://localhost:8002/api/access/v1/login \
  -H 'Content-Type: application/json' \
  -d '{"correo": "ana@empresa-demo.mx", "password": "clave-de-prueba-123"}'
```

El token de acceso lleva los claims que declara el contrato:

| Claim | Contenido |
|---|---|
| `sub` | Identificador del usuario. |
| `empresa` | Valor de `EMPRESA_ID`, la empresa dueña del stack. |
| `rol` | Rol del usuario: `administrador`, `agente_n2`, `agente_n1` o `usuario_final`. |
| `permisos` | Permisos efectivos del rol; con esto el frontend dibuja la navegación. |
| `iss` | Emisor del token. |
| `iat` / `exp` | Emisión y expiración; el acceso dura 15 minutos por omisión. |

### Modelos

| Modelo | Para qué |
|---|---|
| `Departamento` | Área de la empresa a la que pertenece un usuario. |
| `Rol` | Catálogo fijo de roles con sus permisos. Se carga con `make seed`. |
| `Usuario` | Persona que entra al help desk. Se identifica por **correo**, no por nombre de usuario. |
| `Perfil` | Datos de la persona que no hacen falta para autenticarla (puesto, teléfono, onboarding). |
| `ActivationToken` | Enlace de activación de un solo uso, guardado como hash y con vencimiento. |
| `OutboxMessage` | Bandeja de salida: el evento se escribe aquí en la misma transacción que lo provoca. |

Un usuario tiene uno de cuatro estados: `activo`, `invitado` (creado sin contraseña, pendiente de activar), `bloqueado` (por intentos fallidos) y `suspendido` (dado de baja). **Solo un usuario `activo` obtiene token.**

El bloqueo llega a los `INTENTOS_ANTES_DE_BLOQUEAR` fallos y **no expira por tiempo**: lo levanta un administrador con `POST /usuarios/{id}/desbloquear`. Eso convierte un intento de adivinar contraseñas en un incidente que alguien atiende, en vez de una espera de quince minutos. El costo es que **al primer administrador de un stack no lo desbloquea nadie**; si se bloquea, hay que liberarlo desde la base. Para una demostración conviene subir el límite o tener una segunda cuenta de administrador.

Los permisos no se preguntan por rol sino por permiso (`tickets:ver`, `tickets:atender`, `tickets:escalar`, `tickets:resolver`, `empresa:configurar`, `usuarios:administrar`), para que un cambio de roles no rompa a los servicios que los consumen. `tickets:resolver` lo cargan `agente_n2` y `administrador`, y es lo único que separa a N2 de N1; ver la decisión 5 del [ADR](docs/ADR-198-ACCESOS.md).

### Firma del token

El token se firma con **RS256**. La llave privada vive solo en este servicio y los demás validan con la pública, que se publica en `GET /api/access/v1/.well-known/jwks.json`. Con HS256 habría que repartirles el `SECRET_KEY`, y quien lo tenga no solo verifica tokens: los fabrica.

La llave se toma de `JWT_PRIVATE_KEY`. Para generar una:

```bash
make llaves
```

Imprime la llave en una sola línea, con los saltos escapados, lista para pegarla en el `.env` o en un secreto de Kubernetes. En desarrollo, si la variable está vacía se genera una en `build/jwt-dev.pem`, que no se versiona; se guarda en disco a propósito, porque una llave por proceso daría llaves distintas en cada worker de gunicorn. Fuera de desarrollo, sin esa variable el servicio no arranca.

Cada llave se identifica con un `kid`, que es su huella según el RFC 7638, y los tokens lo llevan en la cabecera para que quien valide sepa cuál aplicar. Al rotar, se publica la llave nueva antes de empezar a firmar con ella.

Si vienes de otro servicio y necesitas validar estos tokens, está todo en [`docs/validar-el-token.md`](docs/validar-el-token.md): la configuración, el fragmento de permisos y cómo comprobarlo.

Por qué el servicio está hecho así —la empresa como configuración, los permisos en el token, los cuatro estados del usuario y la firma RS256— está en [`docs/ADR-198-ACCESOS.md`](docs/ADR-198-ACCESOS.md).

El contrato de [`contracts/access/openapi.yaml`](../../contracts/access/openapi.yaml) se escribe a mano, porque declara endpoints que este servicio todavía no sirve y que Plataforma y Frontend ya necesitan leer. Para comprobar que el código y el contrato siguen concordando:

```bash
make openapi
```

Genera el esquema desde el código a `build/openapi.generado.yaml`, que no se versiona, y lo compara con el contrato. Nunca escribe sobre el contrato. Falla si el código sirve una operación que el contrato no declara, o si los campos de una respuesta no concuerdan entre los dos.

### Variables de entorno

Las define `.env.example`. Las que importan:

| Variable | Para qué | Por omisión |
|---|---|---|
| `SECRET_KEY` | Clave de Django. Obligatoria fuera de desarrollo. | — |
| `DEBUG` | Modo desarrollo. | `false` |
| `PORT` | Puerto del servidor. | `8002` |
| `EMPRESA_ID` | Empresa del stack; va en el claim `empresa`. | `empresa-demo` |
| `ACCESS_TOKEN_MINUTOS` | Vigencia del token de acceso. | `15` |
| `REFRESH_TOKEN_DIAS` | Vigencia del token de refresco. | `1` |
| `DATABASE_URL` | Base del servicio. Sin ella se usa SQLite. | — |
| `JWT_PRIVATE_KEY` | Llave privada RSA en PEM. Obligatoria fuera de desarrollo. | — |
| `INTENTOS_ANTES_DE_BLOQUEAR` | Fallos de contraseña antes de bloquear la cuenta. | `3` |
| `PROVISIONER_TOKEN` | Secreto compartido con el aprovisionador para `bootstrap-admin`. Sin él, ese endpoint responde 401 a todo. | — |
| `BROKER_URL` | NATS al que publica la bandeja de salida. Sin ella, `publicar_eventos` no corre. | — |

### Eventos que emite

El catálogo vive en [`contracts/messages/access-eventos-seguridad.yaml`](../../contracts/messages/access-eventos-seguridad.yaml): inicios de sesión exitosos y fallidos, bloqueo de cuenta, cambio de contraseña, alta de usuario y cambio de rol.

Se emiten por el **patrón de bandeja de salida**: el evento se escribe en la base dentro de la misma transacción que lo provoca, y un proceso aparte lo manda al broker.

```bash
python manage.py publicar_eventos      # un pase; para cron o un CronJob
```

Marca `published_at` **solo** después de que el broker confirma, así que un pase interrumpido deja el evento pendiente y el siguiente lo reintenta: puede haber duplicados, nunca pérdidas. El `id` del sobre viaja también en la cabecera `Nats-Msg-Id`, que es donde JetStream y los consumidores buscan la clave para descartarlos.

El subject es el tipo del evento tal cual, `access.login.exitoso`, porque los tipos ya traen el prefijo del origen. Quien consuma se suscribe a `access.>`.

#### TLS con el broker

El publicador admite TLS mutuo opcional, implementado en [`core/broker_tls.py`](core/broker_tls.py). `BROKER_TLS_ENABLED=true` exige `BROKER_URL` con `tls://` y el hostname del certificado del servidor. `BROKER_TLS_CA`, `BROKER_TLS_CERT` y `BROKER_TLS_KEY` indican archivos absolutos montados en ejecución: CA de confianza, certificado del cliente y clave privada sin contraseña interactiva. Se verifica servidor y hostname, con TLS 1.2 o superior y handshake antes de NATS.

Una configuración inválida impide conectar, sin caer a texto claro: una URL `tls://` sin habilitación explícita también falla. Ausente o `false` conserva el transporte previo. Los valores se inyectan desde el entorno real del proceso; no se guardan en Git, en imágenes, en logs ni en argumentos de build, y los mensajes de error nunca los incluyen.

En el chart basta con `broker.tls.enabled` y el `brokerTlsSecret` del servicio: las cuatro variables las inyecta él.

### Reglas del monorepo

Trabaja **solo dentro de esta carpeta**. Si necesitas tocar otra, abre un PR separado o coordínate con sus dueños. Guía: [`CONTRIBUTING.md`](../../CONTRIBUTING.md).

---

<a name="english"></a>

## English

### Responsibility

**What this folder does:** stores the stack's users, departments, roles and permission profiles; authenticates credentials and issues the JWT other services trust; publishes security events for Event Management.

**What it does NOT do:** it knows nothing about tickets, never reads another service's database, and does not resolve which company a user belongs to — each company runs its own stack and the company arrives as configuration (`EMPRESA_ID`).

### Tech stack

Python 3.12 / Django 5 + Django REST Framework, `djangorestframework-simplejwt`, PostgreSQL 16 (SQLite locally when `DATABASE_URL` is unset), OpenAPI via `drf-spectacular`.

### Running locally

```bash
cd services/access
make setup && make test && make run   # http://localhost:8002
```

See the Spanish section above for the endpoint table, token claims and environment variables. Design decisions are written up in [`docs/ADR-198-ACCESOS.md`](docs/ADR-198-ACCESOS.md) (Spanish), and the token validation guide for other services is in [`docs/validar-el-token.md`](docs/validar-el-token.md).

### Monorepo rules

Work **only inside this folder**. If you must change another one, open a separate PR or coordinate with its owners. Guide: [`CONTRIBUTING.en.md`](../../CONTRIBUTING.en.md).
