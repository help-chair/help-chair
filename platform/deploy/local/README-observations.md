# Observaciones con mTLS (opt-in)

`compose.observations.yaml` se combina explícitamente con `compose.yaml`.
El Compose base conserva su comportamiento. Este override reutiliza **el único
broker** del stack; al activarlo, sus clientes Events y Access (incluidos los
workers) pasan a TLS. No mezclar clientes antiguos sin TLS con este modo.

Administrar un `.env` privado fuera del checkout, con permisos restringidos y
las variables vacías documentadas en `.env.example` completadas localmente.
No copiarlo a imágenes, Git o evidencia. No imprimir `compose config`, entorno,
DSN o certificados privados. El `.env` de interpolación suministra solamente las
variables declaradas en los servicios, no todas sus entradas automáticamente.

El operador debe preparar los directorios absolutos indicados por
`BROKER_SERVER_TLS_DIR`, `EVENTS_BROKER_TLS_DIR`, `ACCESS_BROKER_TLS_DIR`,
`PROBLEMS_BROKER_TLS_DIR` y `PROBLEMS_PROVISION_TLS_DIR`, fuera del checkout.
Cada cliente contiene `ca.crt`, `client.crt` y `client.key`; el servidor contiene
`nats.conf`, `ca.crt`, `server.crt` y `server.key`. Los mounts son solo lectura y
no crean silenciosamente directorios faltantes. Ajustar propietario/permisos
para el UID del proceso; la clave del consumidor exige permisos privados.

Copiar `../broker/nats.conf` al directorio privado del servidor como
`nats.conf`; las rutas internas del servidor son `/etc/nats/`. La plantilla
versionada no contiene claves privadas y Compose no genera una PKI. Exige TLS
con verificación de certificado cliente,
mapear identidades distintas a ACL mínimas de Events, Access, consumidor y
aprovisionador, escuchar en 4222, exponer health HTTP en 8222 y activar JetStream
con `store_dir: /data`. El certificado servidor debe incluir el DNS `broker`.
Compose pasa `OBSERVATIONS_NATS_SUBJECT` al servidor como
`NATS_OBSERVATIONS_SUBJECT`; NATS resuelve esa referencia desde su entorno.
Los certificados cliente deben tener los SAN DNS de la plantilla:
`access.help-chair.internal`, `events.help-chair.internal`,
`problems-observations.help-chair.internal`,
`observations-provisioner.help-chair.internal` e
`incidents-observations.help-chair.internal`, cada uno para su identidad.
El consumidor tiene permisos de pull/ack del consumidor durable; solo el
aprovisionador tiene administración del stream/consumer. Revisar la ACL completa
de los flujos existentes Events/Access antes de activar. No usar autorización
abierta ni conceder administración al worker.

El volumen `broker-data` conserva JetStream al recrear el contenedor. Cambiar
desde el broker efímero base no migra sus mensajes automáticamente. La plantilla
separa las cuentas `LEGACY` y `OBSERVATIONS`; tampoco transfiere entre cuentas los
streams históricos de Events/Access. El monitor
continúa limitado a loopback del host, y no es una interfaz de administración
autenticada. Este modo local no acredita aislamiento de red de producción.

Una vez suministrada la configuración privada, desde esta carpeta:

```bash
podman compose --env-file "$PRIVATE_ENV_FILE" -f compose.yaml -f compose.observations.yaml up -d --build
```

`PRIVATE_ENV_FILE` designa la ruta privada, sin secretos en los argumentos.
`problems-provision` usa la misma imagen de Problems y ejecuta
`provision_observations` una vez con su certificado administrativo separado.
Espera a la API sana (migraciones aplicadas) y al broker sano. El worker
`problems-observations` ejecuta `consume_observations` solo después del éxito del
aprovisionamiento; usa su propia identidad de mínimo privilegio. Los nombres de
subject/stream/consumer y los cuatro límites se exigen sin defaults.

El registro de recurrencias es manual y no define frecuencia, N, T ni política:

```bash
podman compose --env-file "$PRIVATE_ENV_FILE" -f compose.yaml -f compose.observations.yaml --profile recurrence run --rm problems-recurrence
```

Exige `PATTERNS_THRESHOLD`, `PATTERNS_WINDOW_DAYS` y `PATTERNS_POLICY`; el runtime
valida positivos y política soportada. No es un scheduler automático. Si faltan
estas entradas, Compose reenvía vacío para permitir otros perfiles; ejecutar
el runner sin valores válidos falla en runtime, sin ejecutar el registro.

## Plan B con secretos externos

`kube/generate.py` genera Problems y Knowledge con referencias obligatorias a
Secrets externos `problems-runtime` y `knowledge-runtime`; no crea sus valores.
Cada Secret necesita `SECRET_KEY`, `DATABASE_URL`, `ALLOWED_HOSTS`, `JWKS_URL`,
`JWT_ISSUER`, `EMPRESA_ID`, `POSTGRES_USER`, `POSTGRES_PASSWORD` y `POSTGRES_DB`.
Prepararlos mediante el mecanismo privado del runtime, sin argumentos con
valores. En este plan cada API y su BD comparten pod: la URL PostgreSQL usa
`127.0.0.1:5432`; debe concordar con las credenciales del mismo Secret. Mantener
identidad/JWKS coherentes con Accesos. Los otros manifiestos quedan intactos.
El modo base no incorpora worker/broker mTLS. El modo seguro se genera aparte:

```bash
python3 platform/deploy/local/kube/generate.py --observations
python3 platform/deploy/local/kube/generate.py --observations --check
```

Solo escribe los cuatro manifiestos de `kube/secure/`: broker persistente,
aprovisionador, consumidor y runner manual. No modifica los manifiestos de API.
Los archivos usan sintaxis JSON válida como YAML, sin dependencias del generador.
No contienen objetos Secret ni valores secretos. Requieren Secrets externos:

| Secret | Contenido obligatorio |
|---|---|
| `broker-config` | `nats.conf`, `ca.crt`, `server.crt`, `server.key` |
| `observations-provisioner-tls` | `ca.crt`, `tls.crt`, `tls.key` de identidad administrativa |
| `problems-observations-tls` | `ca.crt`, `tls.crt`, `tls.key` de identidad consumidora |
| `problems-jobs-runtime` | `SECRET_KEY`, `ALLOWED_HOSTS`, `DATABASE_URL`, `JWKS_URL`, `JWT_ISSUER`, `EMPRESA_ID` |
| `observations-runtime` | Los tres nombres `OBSERVATIONS_NATS_SUBJECT/STREAM/CONSUMER`, los cuatro límites `OBSERVATIONS_MAX_BYTES/MAX_AGE_SECONDS/ACK_WAIT_SECONDS/MAX_DELIVER` y las tres variables `PATTERNS_THRESHOLD/WINDOW_DAYS/POLICY` |

`problems-jobs-runtime` es distinto al Secret de API: los jobs son pods separados
y su `DATABASE_URL` PostgreSQL debe llegar a `host.containers.internal:5445`,
con las credenciales de la misma BD Problems. Nunca usar `127.0.0.1:5432` en esos
jobs: apuntaría al propio pod sin BD. El endpoint del broker en los jobs es
`tls://host.containers.internal:4222`; el certificado del servidor debe incluir
también ese SAN DNS. Los jobs usan `hostNetwork: true` y `hostAliases` para
resolver `host.containers.internal` a `127.0.0.1`, conservando las publicaciones
en loopback. Esto comparte red del host: es una plantilla exclusivamente local,
no un aislamiento equivalente al despliegue Kubernetes de producción. Confirmar
que el proveedor respeta el alias antes de ejecutar.

Los jobs ejecutan como UID/GID 10001 y el broker como 1000. Podman 4.9.3 no
soporta `fsGroup`, por lo que estas plantillas no dependen de él. Un
`initContainer` de la misma imagen Problems ejecuta Python estándar como UID0
**solo dentro del namespace rootless**: lee el Secret original en `/source`
solo lectura con modo 0440; copia sus archivos a un `emptyDir`, asigna su
propietario al UID del proceso y modo 0400. El proceso principal monta esa
copia solo lectura. El init del broker también asigna el directorio del volumen
de datos al UID1000; no cambia recursivamente datos históricos ni resuelve una
migración de cuentas. No usar este modo con Podman rootful ni relajar permisos.

Se verificó este mecanismo con Podman 4.9.3 rootless: dos pods sintéticos,
Secret → init → `emptyDir` → lectura por main UID10001/1000, propietario correcto
y modo 0400. Ambos terminaron con código cero y sus recursos propios se retiraron.
El ensayo usó `python:3.12-slim` local para el mismo código estándar del init;
no acredita el arranque de las imágenes del producto, PKI real, red, ACL o
persistencia del broker. Podman declara soporte para `initContainers`, `emptyDir`,
`envFrom.secretRef`, `secretKeyRef` y aliases de host. Espera Secrets externos en
su formato Kubernetes; no asumir que un secreto de texto creado con
`podman secret create` representa por sí solo un mapa de claves.

Secuencia operativa manual con Podman rootless confirmado, una vez suministrados
los Secrets mediante el mecanismo privado del runtime:

1. Detener el broker base antes de iniciar `kube/secure/broker.yaml`: nunca
   levantar dos brokers ni ejecutar `make kube-up` sobre este modo seguro.
   Conservar datos; no usar reset. Revisar la transición de cuentas JetStream.
2. Arrancar APIs/BD y comprobar Problems ready, migraciones aplicadas y acceso
   a PostgreSQL desde el entorno de los jobs, sin imprimir credenciales.
3. Arrancar el broker seguro y verificar salud y mTLS/identidades/ACL.
4. Ejecutar `podman kube play platform/deploy/local/kube/secure/problems-provision.yaml`
   y comprobar que termina con código cero. Si falla, no iniciar consumidor.
5. Solo después ejecutar `podman kube play platform/deploy/local/kube/secure/problems-observations.yaml`.
6. Cuando proceda, ejecutar `podman kube play platform/deploy/local/kube/secure/problems-recurrence.yaml`
   manualmente y comprobar el resultado. Retirar el pod terminado antes de una
   nueva ejecución, conservando broker, BD y sus datos.

No hay dependencias automáticas entre pods ni programación periódica en este
Plan B. El aprovisionador y runner son `restartPolicy: Never`; el consumidor y
broker son `Always`. La secuencia no afirma que se haya ejecutado el despliegue.

Validación estática, sin conexión a broker ni BD:

```bash
python3 -m unittest discover -s platform/deploy/local -p test_observations_deployment.py
python3 platform/deploy/local/check_compose.py
python3 platform/deploy/local/kube/generate.py --check
python3 platform/deploy/local/kube/generate.py --observations --check
```

La validación no demuestra handshake/ACL, persistencia real, arranque del worker
o recorrido de negocio. Verificarlos con recursos privados antes de desplegar.
