# Knowledge

[![CI: Jenkins](https://img.shields.io/badge/CI-Jenkins-D24939?logo=jenkins&logoColor=white)](Jenkinsfile)

[English below](#english)

## Español

### Alcance y requisitos

Servicio independiente del equipo 5 para artículos y categorías de conocimiento,
con PostgreSQL 16 propio. Python 3.12, Django/DRF, uv, Make y Podman en Linux/WSL.
El [esquema y sus límites](docs/article-schema.md) incluyen migración y admin.
La [matriz de evidencia y conciliación](docs/foundations-evidence.md) distingue
pruebas locales, cobertura KB de #111/#135/#136 y revisiones pendientes.
El [contrato](../../contracts/knowledge/openapi.yaml) está congelado como v1 (1.0.0, #277)
sobre el v0 de #230; `SPECTACULAR_SETTINGS["VERSION"]` es la misma. Sus ocho operaciones de
negocio y la valoración están implementadas. La política #255 usa los roles y scopes
existentes de Accesos; ver [autorización](docs/identity-activation.md). Esta contribución
requiere revisión e integración y no acredita despliegue. Las referencias de Accesos
son externas; no se consultan otras bases de datos.
Clientes previstos: Eventos, Incidencias, Problemas y Service Desk. KB no
registra problemas o errores conocidos ni decide la aplicabilidad de una
solución. Accesos emite identidades; la API valida su contexto antes de autorizar.
Contrato: `contracts/knowledge/`; la exportación de las rutas actuales no sustituye
el diseño v0 revisado en #112/#134. `make openapi` exige OPENAPI_OUTPUT con una ruta
explícita fuera de `contracts/`; rechaza el destino canónico. El resultado describe
solo el runtime y se mantiene separado del contrato de negocio previsto.

Rutas actuales:

| Método y ruta | operationId | Estado |
|---|---|---|
| GET `/api/knowledge/v1/articulos/` | `listarArticulos` | Implementada (#274, `q` de #275) |
| POST `/api/knowledge/v1/articulos/` | `crearArticulo` | Implementada (#274) |
| GET `/api/knowledge/v1/articulos/{id}/` | `consultarArticulo` | Implementada (#274) |
| PATCH `/api/knowledge/v1/articulos/{id}/` | `actualizarArticulo` | Implementada (#274) |
| POST `/api/knowledge/v1/articulos/{id}/publicar/` | `publicarArticulo` | Implementada |
| POST `/api/knowledge/v1/articulos/{id}/archivar/` | `archivarArticulo` | Implementada |
| POST `/api/knowledge/v1/articulos/{id}/usos/` | `registrarUsoArticulo` | Implementada |
| GET `/api/knowledge/v1/soluciones/` | `consultarSoluciones` | Implementada (#275) |
| GET `/health/live`, `/health/ready` | `saludProceso`, `saludBaseDatos` | Existente; fuera de DRF |
| GET `/api/schema/`, `/api/docs/` | — | Esquema runtime y Swagger UI |

Las operaciones de negocio responden 401 sin JWT válido y 403 cuando falta autorización
por rol/scopes; los recursos no visibles conservan 404. El esquema generado documenta el
runtime y coincide con el contrato en
rutas, métodos, campos, enums y códigos; health no aparece en él porque son vistas Django
fuera de DRF, aunque el contrato las declara (igual que el de Problemas).

### API de artículos (#274)

- **Alta (POST):** todo artículo nace en `borrador`, con `visibilidad=soporte` si no se indica.
  Acepta solo `titulo` (≤200), `contenido` (Markdown, se guarda tal cual), `categoria`
  (código o `null`) y `visibilidad`; un cuerpo vacío crea un borrador incompleto. Cualquier otro
  campo es un 400, incluidos los que gestiona el servidor (`id`, `estado`, `autor_id` y fechas).
  Responde 201 con el artículo y la cabecera `Location` relativa.
- **Consulta (GET por id):** el id es el UUID canónico; un id que no sea UUID es un 400 y uno
  inexistente o no accesible es un 404, sin revelar si existe.
- **Edición (PATCH):** solo sobre borradores; un publicado o archivado responde 409
  `estado_no_editable` (se comprueba antes que el cuerpo). Edita los mismos campos que el alta;
  lo omitido se conserva, `categoria: null` quita la categoría y un cuerpo vacío es un 400.
  Publicar, retirar y archivar no se hacen por PATCH. La fila se bloquea durante la edición.
- **Listado (GET):** orden `actualizado_en` descendente e `id` ascendente; `page` (desde 1) y
  `page_size` (20 por defecto, máximo 100; un valor mayor es un 400). Página fuera de rango:
  404, salvo la primera página vacía (200). Filtros: `estado` (borrador, publicado, archivado)
  y `categoria` por código local; un código con formato válido pero desconocido devuelve lista
  vacía y uno con formato inválido es un 400. Un parámetro desconocido o repetido es un 400.
- **Búsqueda `q` (#275):** busca en título y contenido; con `q` presente exige texto no
  blanco de hasta 200 caracteres. `/soluciones/` exige `q` y solo devuelve publicados.
- **Errores:** siempre `{codigo, detalle, campos?}` (`core/errors.py`): `datos_invalidos` (400),
  `no_encontrado` (404), `estado_no_editable` (409), `servicio_no_disponible` (503 si la BD
  no responde; nunca una lista vacía) y, para estados que el contrato no define, los códigos de
  Problemas (`metodo_no_permitido`, `tipo_no_soportado`...). Solo se acepta y devuelve JSON.
- **Identidad y autorización:** JWT RS256 validado contra JWKS de Accesos; sesión del
  admin y Basic Auth no identifican a nadie en la API. `articles/access.py` restringe
  operaciones y audiencia antes de contar o paginar y toma el autor del `sub` validado.
  Rol firmado, scopes, empresa y condiciones del objeto se exigen conjuntamente. N1
  edita sus borradores; N2/admin editan borradores, y publicar/archivar/cambiar audiencia
  exige atender+escalar. Uso/voto requiere publicado accesible e interacción propia,
  incluso admin. La auditoría posterior al commit omite cuerpos y credenciales.
  Fallos JWKS sin clave utilizable responden 503; kid desconocido válido conserva 401.
  Ver [política y límites de evidencia](docs/identity-activation.md).
- **Código:** `articles/serializers.py` mapea los nombres del contrato a los campos en inglés
  con `source=`; `articles/views.py` y `articles/urls.py` definen las rutas; `core/` contiene
  errores, paginación, filtros y piezas de esquema (adaptados de Problems, sin importarlos).
- **Pruebas:** `tests/test_api_articles_{list,create,detail,access}.py` por endpoint y
  `tests/test_runtime_schema.py` (operationId, rutas, códigos, parámetros y campos frente al
  contrato). Las respuestas se validan contra los esquemas del contrato y los cuatro ejemplos
  de lectura se comparan con la fixture canónica. `tests/factories.py` define
  `CategoryFactory` y `ArticleFactory`.

Nomenclatura: el código usa identificadores en inglés (`Category`, `Article`,
`Article.Status`, `Article.Visibility`, `code`, `title`, `status`...) desde la migración
`0002_english_identifiers`, que solo renombra tablas, columnas, CHECK e índice sin tocar
datos. `verbose_name`, etiquetas y mensajes siguen en español; los valores guardados
(`borrador`, `empresa`...) y los nombres públicos del contrato no cambian. La tabla de
renombres está en [el esquema](docs/article-schema.md#identificadores-en-inglés-migración-0002).

### Configuración del proceso

Copiar `.env.example` a `.env`, completar sus valores privadamente y restringir
permisos. Django y Gunicorn cargan el archivo del servicio; el entorno ya inyectado
tiene prioridad. Solo la plantilla vacía se versiona. Seguir la
[guía de configuración privada](docs/dotenv.md), incluidos formato y Compose.
Los secretos obligatorios ausentes impiden arrancar sin revelar valores;
no hay clave predeterminada ni fallback SQLite, tampoco con pytest.

| Variable | Obligatoria | Finalidad y formato |
|---|---|---|
| SECRET_KEY | Sí | Clave Django privada, no vacía, gestionada fuera del repositorio |
| DATABASE_URL | Sí | URI PostgreSQL con usuario, contraseña, host y nombre de BD |
| ALLOWED_HOSTS | Sí | Hosts permitidos separados por comas, sin protocolo ni puerto |
| JWKS_URL | Sí | URL HTTP/HTTPS confiable terminada en /.well-known/jwks.json, sin credenciales, query o fragmento |
| JWT_ISSUER | Sí | Emisor esperado no vacío, comparación exacta |
| EMPRESA_ID | Sí | Empresa del stack no vacía, comparación exacta |
| DEBUG | No | Booleano; el comportamiento normal es sin depuración |
| SERVICE_NAME | No | Nombre del servicio usado en logs |
| LOG_LEVEL | No | Nivel de logging admitido por Python |
| PORT | No | Puerto TCP del servidor gunicorn; entero positivo válido |
| WEB_CONCURRENCY | No | Cantidad positiva de workers gunicorn |
| GRACEFUL_TIMEOUT | No | Segundos positivos para finalizar peticiones al parar |
| DATABASE_CONNECT_TIMEOUT | No | Segundos positivos de espera al conectar PostgreSQL |

Compose necesita también POSTGRES_USER, POSTGRES_PASSWORD y POSTGRES_DB del entorno
privado para provisionar la BD; deben corresponder con DATABASE_URL. Son nombres de
usuario/BD y una contraseña privada no vacía. KNOWLEDGE_IMAGE selecciona la imagen
local; KNOWLEDGE_API_PORT y KNOWLEDGE_DB_PORT permiten puertos de ensayo aislados.
KNOWLEDGE_STOP_GRACE_PERIOD es una duración Compose; si se aumenta GRACEFUL_TIMEOUT,
ajustarla para que el presupuesto del motor siga siendo mayor.

No publicar valores en comandos, historial, logs, capturas, PR o imágenes.
Usar `.env` privado o entorno inyectado por CI; nunca ARG de build.
`.gitignore` y `.dockerignore` excluyen variantes `.env`, claves privadas y `secrets/`.
Antes de publicar, revisar archivos, commits y artefactos con salida saneada.

### Puertos y ejecución local

API: 8006. PostgreSQL: host 5446 → contenedor 5432. Django en el host/WSL conecta
por `localhost:5446`; dentro de la red Compose conecta por `knowledge-db:5432`.
Son conexiones diferentes. PostgreSQL debe estar provisionado con su volumen y
credenciales privadas antes de migrar; no reutilizar una BD de otro servicio.

Desde `services/knowledge`, con el .env privado completado:

```bash
make setup
make migrate
uv run --frozen python manage.py showmigrations articles
make migrate
make run
```

`setup` usa el lock existente; no configura secretos. Sin uv, puede activarse
el entorno virtual creado por setup antes de usar las herramientas; esta
verificación se ejecutó en WSL, no se atribuye una prueba nueva en macOS. La segunda migración no debe
tener operaciones pendientes. `run` también migra antes de servir en desarrollo.
Para cambiar su puerto usar la variable Make `PORT`; el archivo `.env` no configura
Make. El admin requiere un usuario staff de ensayo creado interactivamente; su PK
no es la identidad externa del autor.

### Seed y calidad

Solo en una BD propia de ensayo:

```bash
make seed CONFIRM_DEMO=1
make seed CONFIRM_DEMO=1
make lint
make test
make build CONTAINER=podman
```

El seed carga `articles/fixtures/kb_ejemplos.json`: seis categorías (Red y Wi-Fi,
Accesos y contraseñas, Correo, Impresoras, Software y Base de datos) y 16 artículos de
ejemplo con resumen y pasos claros (14 publicados, 11 de ellos para toda la empresa, un
borrador y un archivado). Reutiliza los cuatro UUID de `kb_demo.json`, así que en una BD
que ya tenía la fixture anterior reemplaza sus textos de relleno. `kb_demo.json` se
conserva solo para las pruebas que reproducen los ejemplos del contrato. Recargar
sobrescribe los ejemplos, conserva sus IDs y no elimina otras filas. Sin confirmación no escribe. No se ejecuta al
arrancar, migrar o construir. Las pruebas requieren un PostgreSQL aislado y un
usuario de ensayo con permiso para crear su BD de test; las credenciales se
generan/inyectan privadamente. No ejecutar `make lock` para estas comprobaciones.

### Imagen y arranque operativo

La imagen local es `ghcr.io/help-chair/hc-knowledge:dev`. El build reúne estáticos
con settings exclusivos sin clave ni BD. La imagen conserva UID/GID 10001 y arranca
gunicorn directamente como proceso principal. El operador inyecta las variables
en ejecución; las siguientes opciones leen el .env privado sin incluir valores en argumentos:

```bash
podman run --rm --env-file .env \
  ghcr.io/help-chair/hc-knowledge:dev python manage.py migrate --noinput
podman run -d --name hc-knowledge --env-file .env -p 8006:8006 ghcr.io/help-chair/hc-knowledge:dev
podman stop --time 40 hc-knowledge
podman start hc-knowledge
```

La BD debe ser alcanzable desde la red de esos contenedores; el operador añade
la red provisionada si corresponde. No pasar la URI del host suponiendo que
`localhost` dentro del contenedor representa al host. Variables opcionales se
incluyen en el archivo privado cuando se necesiten.

`compose.yaml` de esta carpeta ejecuta exclusivamente Knowledge y su PostgreSQL.
`knowledge-migrate` es una tarea previa única; el servidor usa después su CMD
directo, con 40 segundos para parar. El volumen `knowledge-data` pertenece al
proyecto Compose. Desde esta carpeta, con el .env privado completado:

```bash
"$COMPOSE_PROVIDER" --env-file .env -f compose.yaml up --build -d
"$COMPOSE_PROVIDER" --env-file .env -f compose.yaml stop knowledge
"$COMPOSE_PROVIDER" --env-file .env -f compose.yaml start knowledge
```

`--env-file .env` selecciona el archivo privado del servicio para Compose. Usar un
proveedor que comunique los secretos por la API privada del motor, no mediante
argumentos `-e NOMBRE=valor` ni salida verbose/config expandida. El ensayo usa
Docker Compose sobre el socket privado de Podman; no necesita Docker Desktop.
COMPOSE_PROVIDER debe identificar el binario oficial Docker Compose verificado,
con DOCKER_HOST apuntando al socket privado de Podman. El Compose global de
Plataforma usa sus propias variables prefijadas; este flujo utiliza el Compose
del servicio y no modifica otros módulos.

### Comprobaciones y recuperación

```bash
curl --fail http://localhost:8006/health/live
curl --fail http://localhost:8006/health/ready
```

Live no depende de BD; ready hace SELECT 1. Con API ya arrancada, detener solo su
BD de ensayo debe mantener live en 200 y producir ready 503 con `database: down`;
al restaurarla ready vuelve a 200. Un arranque frío bloqueado por migrate o
depends_on es un caso diferente. Ready no demuestra que existan las tablas:
comprobar también la migración y lectura de artículos.

Los logs del servidor y aplicación son JSON a stderr, sin texto de excepciones;
access registra método, estado y duración, no query, URL o cabeceras. Las tareas
Make/migrate/seed tienen salida de consola de operación. No volcar entornos o
DSN completos para diagnosticar errores. SIGTERM permite terminar peticiones;
reservar al motor un tiempo superior al graceful-timeout. Tras reiniciar API/BD
conservar el volumen y verificar IDs/recuentos; no usar `down -v` o flush.

El [runbook de operación](docs/operation-runbook.md) (#269) reúne el procedimiento en el
clúster: entorno, migraciones, probes, SIGTERM, cambio de imagen con vuelta atrás,
recursos de #94 y la evidencia del ensayo.

El esquema del PR #228 y el contrato del PR #230 ya están integrados en develop. Build/ejecución local no acreditan
publicación de imagen, despliegue, pipeline o revisión de consumidores.
Seguir [CONTRIBUTING](../../CONTRIBUTING.md) y CODEOWNERS para la entrega.

## English

Authorization #255 combines signed roles, existing Access scopes, stack company,
article visibility/state and ownership. See [implementation and evidence limits](docs/identity-activation.md)
and the adopted policy linked there. This contribution does not establish deployment.
Private `.env` is supported; consumers never store Access private signing keys.

### Scope and requirements

Team 5 owns this independent knowledge article/category service and its PostgreSQL
16 database. Use Python 3.12, Django/DRF, uv, Make and Podman on Linux/WSL.
The [schema and limitations](docs/article-schema.md) cover migration and admin.
The [evidence and reconciliation](docs/foundations-evidence.md) separates local
verification, the Knowledge portion of #111/#135/#136 and pending reviews.
The [contract](../../contracts/knowledge/openapi.yaml) is frozen as v1 (1.0.0, #277) on top
of the #230 v0, matching `SPECTACULAR_SETTINGS["VERSION"]`. Its eight business operations are
implemented, with feedback and the adopted #255 role/scope/object policy. Review
and integration of this contribution remain pending; it does not establish deployment.
Access identities remain external references; no other service database is read.
Planned clients are Events, Incidents, Problems and Service Desk. KB does not
record problems/known errors or decide applicability. Access issues identities;
the future business API must validate their context.
The reviewed v0 contract belongs in `contracts/knowledge/` through #112/#134;
exporting the currently implemented routes does not replace it. `make openapi`
requires an explicit OPENAPI_OUTPUT path outside `contracts/` and rejects contract
overwrites. Its result describes only the runtime, separately from business design.

Current routes: GET/POST `/api/knowledge/v1/articulos/` and GET/PATCH
`/api/knowledge/v1/articulos/{id}/` (#274), plus `/health/live`, `/health/ready`,
`/api/schema/` and `/api/docs/`, plus POST `.../{id}/publicar/`, `.../{id}/archivar/`,
`.../{id}/usos/` and GET `/api/knowledge/v1/soluciones/` (which requires `q`). Health is
declared in both contracts but stays outside DRF, so the runtime export omits it.

Article API (#274): new articles are always drafts (`soporte` audience by default); request
bodies accept only `titulo`, `contenido`, `categoria` and `visibilidad`, and any other field is
a 400. PATCH edits drafts only (409 `estado_no_editable` otherwise); an empty body is a 400 and
`categoria: null` clears the category. A non-UUID id is a 400, a missing or inaccessible one a
404. The list is ordered by `actualizado_en` desc and `id` asc, paginated with `page`/`page_size`
(20 by default, max 100), and filtered by `estado` and `categoria` code (an unknown code returns
an empty list); `q` searches title and content (#275). Errors always use `{codigo, detalle,
campos?}`; an unreachable database is a 503. Authorization lives only in `articles/access.py`:
Access RS256 JWT verification is active. The adopted #255 policy combines signed role,
existing scopes, stack company, visibility/state and ownership. A role alone never grants
access. Positive HTTP tests use the production policy with real signed JWTs; only the
separate metrics helper retains synthetic mappings. The author comes from the validated sub.

Naming: code identifiers are in English (`Category`, `Article`, `Article.Status`,
`Article.Visibility`, `code`, `title`, `status`...) since migration
`0002_english_identifiers`, which only renames tables, columns, CHECK constraints and the
index without touching data. `verbose_name`, labels and messages stay in Spanish; stored
values (`borrador`, `empresa`...) and the contract's public names are unchanged.

### Process configuration

Copy `.env.example` to a private `.env`, complete it and restrict permissions.
Django and Gunicorn read that file; already injected variables take precedence.
Only the empty template is versioned. See [configuration instructions](docs/dotenv.md).
Missing required configuration prevents startup with the variable name only.
There is no default secret or implicit SQLite backend, including under pytest.

| Variable | Required | Purpose and format |
|---|---|---|
| SECRET_KEY | Yes | Nonempty private Django key managed outside the repository |
| DATABASE_URL | Yes | PostgreSQL URI containing user, password, host and database |
| ALLOWED_HOSTS | Yes | Comma-separated allowed hostnames, without scheme or port |
| JWKS_URL | Yes | Trusted HTTP/HTTPS URL ending in /.well-known/jwks.json, without credentials/query/fragment |
| JWT_ISSUER | Yes | Nonempty expected issuer, exact match |
| EMPRESA_ID | Yes | Nonempty stack company identifier, exact match |
| DEBUG | No | Boolean; normal operation disables debugging |
| SERVICE_NAME | No | Service name included in logs |
| LOG_LEVEL | No | Supported Python logging level |
| PORT | No | Valid positive TCP port for gunicorn |
| WEB_CONCURRENCY | No | Positive number of gunicorn workers |
| GRACEFUL_TIMEOUT | No | Positive request shutdown budget in seconds |
| DATABASE_CONNECT_TIMEOUT | No | Positive PostgreSQL connection timeout in seconds |

Compose also requires privately supplied POSTGRES_USER, POSTGRES_PASSWORD and
POSTGRES_DB matching DATABASE_URL: user/database names and a nonempty private
password. KNOWLEDGE_IMAGE selects the local image; KNOWLEDGE_API_PORT and
KNOWLEDGE_DB_PORT allow isolated test ports.
KNOWLEDGE_STOP_GRACE_PERIOD is a Compose duration; increase it when raising
GRACEFUL_TIMEOUT so the engine always allows a longer shutdown budget.

Keep values out of command history, logs, screenshots, PRs and images. Supply
them privately through `.env` or the injected CI environment, never
build ARGs. Ignore rules exclude private `.env` variants, keys and `secrets/`.
Review files, commits and artifacts with sanitized output before publication.

### Local execution, seed and quality

API: 8006. PostgreSQL host port 5446 maps to internal 5432. Host/WSL uses
`localhost:5446`; containers on the Compose network use `knowledge-db:5432`.
Provision the service's own database, volume and private credentials first.
With the process environment already supplied, from `services/knowledge` run:

```bash
make setup
make migrate
uv run --frozen python manage.py showmigrations articles
make migrate
make run
```

Setup uses the existing lock without configuring secrets. Without uv, activate
the virtualenv created by setup before invoking its tools if needed. This
verification was run on WSL, not a new macOS validation. The second migration
must have no pending operations. Development `run` also migrates before serving;
change its port with the Make variable PORT, not an `.env` entry. Create any local
test staff user interactively; its PK is not the external article author identity.

Only against an isolated test database:

```bash
make seed CONFIRM_DEMO=1
make seed CONFIRM_DEMO=1
make lint
make test
make build CONTAINER=podman
```

Seed loads `articles/fixtures/kb_ejemplos.json`: six categories and 16 example
articles with a clear summary and steps (14 published, 11 of them company-wide, one
draft and one archived). It reuses the four UUIDs of `kb_demo.json`, so it replaces the
old placeholder texts in an existing DB. `kb_demo.json` stays only for the tests that
reproduce the contract examples. Reloading overwrites those examples, preserves their
IDs and leaves other rows intact. Without confirmation it performs no writes.
Seed never runs automatically during startup, migration or build. Tests need their
own PostgreSQL and a privately provisioned role allowed to create the test DB.
Do not regenerate the lock for these checks.

### Image, Compose and verification

Image: `ghcr.io/help-chair/hc-knowledge:dev`. Static assets are built with separate
settings requiring no key or database. UID/GID 10001 runs gunicorn directly as the
main process. The Podman commands in the Spanish section read the private .env, migrate once, run, stop with an explicit budget and restart. Optional variables may also be included in the private file. Supply a reachable database and the
provisioned container network as needed: container localhost is not the host.

This directory's `compose.yaml` runs only Knowledge and its PostgreSQL. The
`knowledge-migrate` one-shot task precedes the server, which uses the direct CMD
and a 40-second stop budget. The Compose project owns `knowledge-data`. Run the
Compose up/stop/start commands in the Spanish section from this directory.
`--env-file .env` selects the private service configuration. Use a provider communicating
secrets through the private engine API, excluding expanded secrets from command
arguments or verbose/config output. The verification uses Docker Compose with a
private Podman socket, without Docker Desktop. COMPOSE_PROVIDER must name the
verified official Docker Compose binary. The shared global Compose uses its own
prefixed variables; this flow uses the service-local Compose only.

Check `/health/live` and `/health/ready` on API port 8006. After startup, stopping
only the test database must preserve live 200 and return ready 503 with
`database: down`; restoring it must recover ready 200. A cold start waiting for
migration/depends_on is a separate case. SELECT 1 does not prove schema readiness:
also verify the migration and article query.

Server/application logs are JSON on stderr without exception text; access logs
contain method, status and duration, excluding URL/query/headers. Make/migration/
seed output is operational console output. Never dump environments or DSNs for
diagnosis. SIGTERM permits in-flight work to finish; allow more time in the engine
than graceful-timeout. Verify IDs/counts after restart while retaining the volume;
do not use `down -v` or flush.

The [operations runbook](docs/operation-runbook.md) (#269) covers cluster operation:
environment, migrations, probes, SIGTERM, image change and rollback, #94 resources
and the rehearsal evidence.

The schema from PR #228 and contract from PR #230 are integrated in develop. Local build/run does not prove image publication,
deployment, pipeline execution or consumer approval. Follow
[CONTRIBUTING (Spanish, primary)](../../CONTRIBUTING.md) and CODEOWNERS for delivery.
