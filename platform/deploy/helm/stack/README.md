# hc-stack: chart de Helm del stack de una empresa

Crea **todo lo que necesita una empresa** en su propio namespace: un servicio Django con su PostgreSQL por cada archivo de `services/`, el broker (NATS) y, según el ambiente, Mailpit, ingress, aislamiento de red y cuotas. El mismo chart sirve para `dev`, `testing` y `production`; solo cambia el archivo de valores.

> Probado con Helm 4.3 (`helm lint`, `helm template`) y validado contra el esquema de Kubernetes 1.35 con kubeconform: `make helm-check` (o `make deploy-check` para validar también el compose). **No** se instaló en un clúster real: eso se hace en la fase 3, cuando exista el clúster de testing.

## Estructura

```
platform/deploy/helm/
├── check.sh                  # helm lint + helm template + kubeconform de los 3 ambientes (make helm-check)
└── stack/
    ├── Chart.yaml
    ├── values.yaml           # valores por defecto (todos los servicios los heredan)
    ├── values-dev.yaml       # clúster local (k3d, kind, minikube)
    ├── values-testing.yaml   # VM de testing
    ├── values-production.yaml
    ├── services/             # UN ARCHIVO POR SERVICIO: lo edita su equipo
    │   ├── events.yaml  access.yaml  requests.yaml
    │   └── incidents.yaml  problems.yaml  knowledge.yaml
    └── templates/
        ├── app.yaml          # Deployment (+ initContainer de migraciones) y Service por servicio
        ├── configmap.yaml    # variables no secretas
        ├── secrets.yaml      # opcional (secrets.create)
        ├── db.yaml           # StatefulSet con PVC + Service headless por servicio
        ├── broker.yaml  mailpit.yaml  ingress.yaml
        ├── networkpolicy.yaml  quota.yaml
        └── _helpers.tpl  NOTES.txt
```

## Cómo se combinan los valores

De menor a mayor prioridad:

1. `defaults` de `values.yaml`: réplicas, recursos, sondas, seguridad, imagen de PostgreSQL...
2. `services/<nombre>.yaml`: lo que el equipo dueño declara de su servicio.
3. `serviceOverrides.<nombre>` de `values-<ambiente>.yaml`: ajuste de un servicio en un ambiente sin tocar el archivo del equipo.
4. `--set` de la línea de comandos.

Los mapas se combinan en profundidad: si `events.yaml` solo cambia `db.resources.limits.memory`, conserva el resto de `defaults`.

## Qué crea cada servicio

| Recurso | Nombre | Notas |
|---|---|---|
| Deployment | `<servicio>` | Sondas de arranque, vida y disponibilidad (`/health/live`, `/health/ready`), `resources`, usuario no root |
| initContainer `migrate` | | Corre `manage.py migrate` antes de arrancar; reintenta hasta que la BD responda. Se desactiva con `migrate: false` |
| Service | `<servicio>` | ClusterIP en el puerto del servicio |
| ConfigMap | `<servicio>-config` | `SERVICE_NAME`, `PORT`, `DEBUG`, `LOG_LEVEL`, `ALLOWED_HOSTS`, `WEB_CONCURRENCY`, `TENANT_ID`, `EMPRESA_ID`, `BROKER_URL`, `EMAIL_HOST`, `EMAIL_PORT` y el `env` del servicio |
| Secret (referencia) | `<servicio>-secret` | Claves `SECRET_KEY` y `POSTGRES_PASSWORD`; Problems/Knowledge requieren además `DATABASE_URL` externa |
| StatefulSet + PVC | `<servicio>-db` | Una PostgreSQL por servicio, con volumen propio |
| Service headless | `<servicio>-db` | La app se conecta a `<servicio>-db:5432` |

Además, una vez por stack: `broker` (NATS con JetStream), `mailpit` (solo dev y testing), `Ingress`, `NetworkPolicy`, `ResourceQuota` y `LimitRange`.

## Instalar un stack

```bash
helm upgrade --install empresa-demo platform/deploy/helm/stack \
  -n empresa-demo --create-namespace \
  -f platform/deploy/helm/stack/values-testing.yaml \
  --set global.tenantId=empresa-demo \
  --set global.imageTag="$(git rev-parse HEAD)"
kubectl -n empresa-demo get pods
```

- Para varios ambientes, **namespace = release = `<empresa>-<ambiente>`** y
  `global.tenantId` conserva solo la empresa. Configurar también un host distinto;
  consultar [secretos por ambiente](../../secrets/README.md).
- `global.imageTag` es obligatorio: usa el SHA del commit (etiqueta inmutable). El chart se niega a renderizar sin él.
- Quitar el stack: `helm uninstall empresa-demo -n empresa-demo`. Los PVC y los Secret **se conservan** a propósito (para no perder datos); `kubectl delete ns empresa-demo` los borra.
- Para una empresa nueva, usar la [plantilla por empresa](#stack-de-una-empresa-desde-la-plantilla): genera el namespace, los nombres, el host y los secretos a partir del identificador y el subdominio.

## Stack de una empresa desde la plantilla

Con dos datos, el identificador de la empresa y su subdominio, el chart genera el namespace, los nombres, el host y los secretos del stack. Sin `global.empresaId`, el chart funciona igual que antes con `global.tenantId`.

```bash
EMPRESA=acme SUBDOMINIO=acme AMBIENTE=testing
NS="empresa-${EMPRESA}-${AMBIENTE}"
helm upgrade --install "$NS" platform/deploy/helm/stack \
  -n "$NS" --create-namespace \
  -f "platform/deploy/helm/stack/values-${AMBIENTE}.yaml" \
  --set-string global.empresaId="$EMPRESA" \
  --set-string global.subdomain="$SUBDOMINIO" \
  --set-string global.environment="$AMBIENTE" \
  --set global.baseDomain=<dominio> \
  --set global.imageTag="$(git rev-parse HEAD)"
```

### Entradas

| Valor | Obligatorio | Formato |
|---|---|---|
| `global.empresaId` | sí | Minúsculas, números y guiones (`acme`), sin el prefijo `empresa-` |
| `global.subdomain` | sí | Nombre DNS (`acme`). El host es `<subdomain>.<baseDomain>` |
| `global.environment` | no | `dev`, `testing` o `production`. Agrega el sufijo al namespace |

`global.baseDomain`, `global.imageTag` y `values-<ambiente>.yaml` son los mismos para todas las empresas de un ambiente.

### Qué se genera

| Qué | Valor |
|---|---|
| Identificador: `EMPRESA_ID`, `TENANT_ID` y la etiqueta `app.kubernetes.io/instance` | `empresa-<empresaId>` |
| Namespace y release | `empresa-<empresaId>-<environment>`, o `empresa-<empresaId>` sin ambiente |
| Host del Ingress y `ALLOWED_HOSTS` | `<subdomain>.<baseDomain>`. Si se define `ingress.host`, lo reemplaza |
| Ingress y su certificado TLS | `empresa-<empresaId>` y `empresa-<empresaId>-tls` |
| Secretos | Ver la tabla siguiente |

El chart no crea el objeto Namespace, porque Helm guarda el release dentro de él: se crea con `--create-namespace`. Cada recurso lleva `metadata.namespace`, y el chart se niega a instalar si `-n` no es el namespace esperado; el error indica el `-n` correcto. El namespace no puede pasar de 53 caracteres, el límite de Helm para el nombre del release.

### Secretos de la empresa

Con `secrets.create: true` (dev y testing), el chart genera **todos** los Secret del stack. Son distintos en cada empresa, se conservan en cada `helm upgrade` (`lookup`) y sobreviven a `helm uninstall` (`helm.sh/resource-policy: keep`).

| Secret | Claves |
|---|---|
| `<servicio>-secret` de access, events, incidents y requests | `SECRET_KEY` y `POSTGRES_PASSWORD` |
| `problems-secret` y `knowledge-secret` | `SECRET_KEY`, `POSTGRES_PASSWORD` y `DATABASE_URL` con la misma contraseña. Es alfanumérica, así que no necesita codificación URI |
| `access-jwt` | `JWT_PRIVATE_KEY`: llave RSA de 4096 bits (PEM PKCS#1) con la que Accesos firma los JWT de la empresa |
| `service-account`, y `demo-admin` si `seed.enabled` | `PASSWORD` |

- **Producción** (`secrets.create: false`): no se genera ninguno; los crea el aprovisionador ([secretos por ambiente](../../secrets/README.md)).
- **Sin `global.empresaId`:** se conserva el comportamiento anterior. El chart no genera `access-jwt` ni los Secret de Problems y Knowledge.

### Ubicar todo lo de una empresa

Todos los recursos llevan `app.kubernetes.io/instance=empresa-<empresaId>` y `app.kubernetes.io/part-of=help-chair`. Los PVC de las bases de datos heredan las etiquetas del selector de su StatefulSet. El Secret TLS lo crea cert-manager en el mismo namespace.

```bash
kubectl get all,configmap,secret,pvc,ingress,networkpolicy -A -l app.kubernetes.io/instance=empresa-acme
```

### Comprobar dos empresas sin clúster

`make helm-check` corre `helm/tests/test_tenants.py`, que renderiza dos empresas y comprueba:
- que ningún recurso repite tipo, namespace y nombre, y que los hosts son distintos;
- que todos los recursos llevan las etiquetas y el identificador de su empresa;
- que los secretos y las llaves JWT son distintos, y que `DATABASE_URL` usa la contraseña de su Secret;
- que las entradas inválidas fallan con un mensaje claro.

## Cómo agregar un servicio al stack

1. **Copia** el archivo de un servicio parecido: `cp services/requests.yaml services/<nuevo>.yaml`.
2. **Edita** el archivo nuevo (el nombre del archivo y `name` deben coincidir; el chart lo comprueba):

   | Clave | Qué poner |
   |---|---|
   | `name` | Nombre del servicio, igual que el archivo (`incidents`) |
   | `port` | El mismo `PORT` del servicio (Makefile y `.env.example`) |
   | `image.repository` | `hc-<servicio>`; el registro y la etiqueta salen de `global` |
   | `ingress.path` | Prefijo público, p. ej. `/api/incidents`. Déjalo vacío para no publicarlo |
   | `env` | Variables propias (se guardan como texto). Las secretas **no** van aquí |
   | `db.image` | Solo si no usas `postgres:16-alpine` (Eventos usa TimescaleDB) |
   | `resources`, `db.resources`, `db.storage` | Solo si necesitas más que los valores por defecto |
   | `migrate: false` | Si el servicio no usa `manage.py migrate` |
   | `db.enabled: false` | Si el servicio no tiene base de datos |

3. **Cumple el contrato del chart**: el contenedor lee `PORT`, `SECRET_KEY` y `DATABASE_URL` del entorno, expone `/health/live` y `/health/ready` y corre con el UID 10001 (así lo hace la plantilla de `platform/templates/django-service`).
4. **Dueño del archivo**: agrega su línea a `.github/CODEOWNERS` (ver más abajo).
5. **Valida**: `make helm-check` desde la raíz del repositorio.
6. **PR** a `develop` con el título `feat(deploy): agrega <servicio> al stack`, y menciona a Plataforma.

Para quitar un servicio de un solo ambiente sin borrar su archivo: `serviceOverrides.<nombre>.enabled: false` en el `values-<ambiente>.yaml`.

## Secretos

Cada servicio necesita `<servicio>-secret` con `SECRET_KEY` y `POSTGRES_PASSWORD`. Problems y Knowledge requieren además `DATABASE_URL` completa y siempre usan Secret externo; consultar su sección específica abajo.

- **dev y testing:** `secrets.create: true` genera los Secret de servicios sin `externalRuntimeSecret`, los conserva en cada `helm upgrade` y omite Problems/Knowledge. Con `global.empresaId` genera todos, incluida la llave JWT ([plantilla por empresa](#secretos-de-la-empresa)).
- **producción y flujo externo uniforme:** `secrets.create: false` y
  `defaults.externalRuntimeSecret: true`; crear los Secret **antes** de instalar
  con el [comando documentado](../../secrets/README.md). Incluye DATABASE_URL por
  servicio, protege las credenciales de los argumentos de procesos y documenta
  rotación, migración de instalaciones existentes y separación empresa/ambiente.

Sin el Secret, los pods quedan en `CreateContainerConfigError` hasta que exista.

## Ambientes

| | `dev` | `testing` | `production` |
|---|---|---|---|
| Etiqueta de imagen | `dev` | `develop` (Jenkins pone el SHA) | obligatoria (`--set`) |
| Secretos | chart; Problems/KB externos, salvo con `empresaId` | chart; Problems/KB externos, salvo con `empresaId` | los crea el aprovisionador |
| Mailpit | sí | sí | no (SMTP real) |
| Ingress | no | sí (`traefik`) | sí, con TLS (cert-manager) |
| Broker con volumen | no | no | sí |
| NetworkPolicy y cuotas | optativo | sí | sí |
| Almacenamiento de cada BD | 512Mi | 1Gi | 5Gi |

## Cuánto ocupa un stack (con los valores por defecto)

El aislamiento incluye entrada y salida, DNS e ingress selectivo. Las excepciones
de gateway/aprovisionador/SMTP y la prueba `make test-isolation` se documentan en
[aislamiento y cuotas](../../cluster/README-isolation.md). Las cifras históricas
de la tabla siguiente no incluyen todos los workers actuales; usar el presupuesto
renderizado y los valores actualizados de esa guía para configurar cuotas.

Calculado sobre el chart renderizado, sin contar el sistema ni otros stacks:

| Ambiente | Pods | Memoria (requests / límites) | CPU (requests / límites) |
|---|---|---|---|
| testing | 14 | 1.69 GiB / 3.44 GiB | 0.68 / 6.50 |
| production | 13 | 1.66 GiB / 3.38 GiB | 0.65 / 6.25 |

Los `requests` son los que el planificador reserva: dividen la capacidad de la VM entre las empresas. Ajústalos con el consumo real (`kubectl top pods`) antes de la fase 4.

## Validar en CI

```bash
make helm-check
```

Ejecuta, para `dev`, `testing` y `production`: `helm lint`, `helm template` y, si está instalado, `kubeconform` contra el esquema de Kubernetes. Después corre las pruebas de aislamiento y las de la [plantilla por empresa](#comprobar-dos-empresas-sin-clúster). Lo corre Jenkins con `platform/deploy/Jenkinsfile` cuando cambia algo de `platform/deploy/` (etapa **Helm**; ver `platform/deploy/README.md`). El agente necesita `helm` y `kubeconform`; en CI, `kubeconform` es obligatorio.

## CODEOWNERS

Plataforma es dueña del chart y cada equipo de su propio archivo (en `CODEOWNERS` gana la última regla que coincide, así que estas líneas van **al final**):

```
/platform/deploy/                                          @<org>/team-platform
/platform/deploy/helm/stack/services/events.yaml           @<org>/team-events
/platform/deploy/helm/stack/services/access.yaml           @<org>/team-access
/platform/deploy/helm/stack/services/requests.yaml         @<org>/team-requests
/platform/deploy/helm/stack/services/incidents.yaml        @<org>/team-incidents
/platform/deploy/helm/stack/services/problems.yaml         @<org>/team-problems
/platform/deploy/helm/stack/services/knowledge.yaml        @<org>/team-problems
```

## Fuera de este chart

- **El frontend** es global (una sola instalación para todas las empresas) y se despliega aparte. Aquí solo se enruta: si defines `frontend.externalName`, el ingress de la empresa sirve `/` hacia él.
- **El gateway y el directorio de empresas** son globales y tampoco van por empresa.
- **Respaldos** (`pg_dump` en un CronJob), **HPA** y **cert-manager** llegan en la fase 3.
- La imagen de Eventos (`timescale/timescaledb:latest-pg16`) es mutable: fija una versión concreta cuando se decida.

## Broker mTLS y recurrencia optativos

El comportamiento anterior se conserva con `broker.tls.enabled=false` y los
nuevos workers desactivados. Para activar TLS se requiere persistencia y
`broker.tls.configSecret` externo, con `nats.conf` y certificados montados
solo lectura en `/etc/nats`. El archivo administrado por Plataforma debe exigir
`handshake_first: true` y mTLS (verify/verify_and_map), mapear identidades
por certificado y limitar permisos por servicio y subject exacto. Configurar
JetStream persistente en `/data` y monitor HTTP interno en 8222; no publicar
monitor mediante ingress. El chart no puede inspeccionar ni validar el Secret.
No contiene CA, certificados o claves privadas, ni genera el Secret de NATS.

`broker.url` permite el hostname cubierto por el certificado; con TLS debe
usar `tls://`. Access y Events declaran `brokerClient: true`; necesitan cada
uno `serviceOverrides.<servicio>.brokerTlsSecret` externo distinto, con
`ca.crt`, `tls.crt` y `tls.key`. Se montan en `/etc/broker-tls` con modo
0440 y grupo del proceso. Sus API y workers reciben las variables
`BROKER_TLS_ENABLED/CA/CERT/KEY`. Los demás servicios no adquieren identidad
broker. Revisar estos cambios con CODEOWNERS de Plataforma y consumidores.

`problemsObservations.enabled` crea el consumidor con la misma imagen
Problems; `problemsObservations.provision.enabled` crea un Job explícito que
ejecuta `manage.py provision_observations`. Ambos requieren TLS habilitado,
URL TLS, subject exacto, stream y consumer configurados expresamente. El Secret
`problemsObservations.tlsSecret` pertenece solo al consumidor Problems; el
aprovisionador usa otro Secret en `provision.tlsSecret` y los límites explícitos
`maxBytes/maxAgeSeconds/ackWaitSeconds/maxDeliver`. La identidad normal no debe
tener permisos de administración JetStream. El Job no es un hook ni un init de
API: ejecutarlo/completarlo antes de activar el consumidor; para reprovisionar
configuración, retirar/recrear únicamente ese Job completado mediante operación
aprobada. No desplegar productor Incidencias ni inventar su ACL aquí.

`recurrence.enabled` crea CronJob `run_recurrence` con `suspend: true` por
defecto y concurrencia Forbid, sin reintentos del Job. Requiere `schedule` UTC,
`threshold`, `windowDays` y `policy` expresos, sin valores de negocio por
defecto. Empresa proviene del ConfigMap Problems (`global.tenantId`), tanto
para el consumidor como para la tarea. Activar solo con política y frecuencia
aprobadas y después de migraciones y aprovisionamiento. Las referencias y
renderizados no acreditan despliegue, funcionamiento TLS ni aceptación funcional.

La configuración segura separa las cuentas LEGACY y OBSERVATIONS. Adoptarla sobre
un broker existente requiere revisar y preservar sus streams/durables: no mover
ni borrar automáticamente datos al cambiar de cuentas. La configuración externa
debe usar las mismas rutas de certificados y subject que la guía de broker.

## Secret externo obligatorio de Problems y Knowledge

Problems y Knowledge declaran `externalRuntimeSecret: true`. Incluso cuando
`secrets.create: true` en dev/testing, el chart omite generar sus Secret y
conserva la generación anterior de los otros servicios. La excepción es la
[plantilla por empresa](#secretos-de-la-empresa): con `global.empresaId` y
`secrets.create: true`, el chart genera los dos Secret con sus tres claves. Antes de instalar,
Plataforma debe suministrar un Secret externo por servicio, con nombres según
`secretName` (por defecto `problems-secret` y `knowledge-secret`) y tres claves:
`SECRET_KEY`, `POSTGRES_PASSWORD` y `DATABASE_URL`. API, migraciones, seeds,
consumidor, aprovisionador y CronJob leen referencias al mismo Secret; PostgreSQL
lee su contraseña desde `POSTGRES_PASSWORD`.

El origen local es el `.env` privado administrado fuera de Git. Transferir sus
claves mediante el mecanismo de secretos autorizado, sin imprimir valores,
ponerlos en argumentos de comandos ni guardarlos en values o manifests. No
copiar mecánicamente una URL local: la `DATABASE_URL` del Secret de Kubernetes
debe usar PostgreSQL, usuario y base efectivos del servicio (`db.user/db.name`,
por defecto el nombre del servicio), hostname interno `<servicio>-db` y puerto
5432 en el namespace de la empresa. Si se usa un FQDN, debe corresponder a ese
namespace. Codificar correctamente usuario y contraseña como componentes URI;
la contraseña decodificada debe coincidir con `POSTGRES_PASSWORD`. La URL
completa es un secreto y nunca se ensambla por sustitución sin codificación para
estos dos servicios. El chart no puede comprobar el contenido del Secret.

Mantener la misma contraseña que el volumen PostgreSQL existente: cambiar un
Secret no rota automáticamente la contraseña de una base ya inicializada.
No desactivar `externalRuntimeSecret` para evitar este requisito. Rotación y
aprovisionamiento privados requieren procedimiento operativo acordado; ninguna
validación estática acredita que el Secret existe ni que sus valores coinciden.
