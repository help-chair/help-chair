# Aprovisionamiento automático — #349

Job parametrizado con `platform/deploy/Jenkinsfile.provision`. Sustituye la
instalación manual de #359 cuando está disponible. No sustituye verificación de
correo, reserva de subdominio, cupo ni la entrega del administrador de #350.
No marca una empresa como `active` por haber terminado Helm. La invitación opcional
del administrador se configura en [README-admin.md](README-admin.md); requiere
el frontend compatible antes de habilitar `INITIALIZE_ADMIN`.

## Dependencias y configuración

Integrar #351/PR448 y #359/PR449 antes de ejecutar. El controlador importa las
validaciones del instalador manual y comprueba el aislamiento del chart; no copia
esas contribuciones. #99 ya proporciona gestión externa de Secrets. Requiere
Python 3, uv, Helm 3 con driver `secret` o `configmap`, kubectl y OpenSSL.

Crear un job Pipeline separado, con Script Path
`platform/deploy/Jenkinsfile.provision`, desde una revisión que contenga sus
dependencias. Restringir ejecución y configuración a operadores autorizados de
Plataforma. El Jenkinsfile y sus IDs de credenciales no crean el job ni credenciales.
`casc.yaml` permanece intacto.

| Configuración | Procedencia y propósito |
|---|---|
| `kubeconfig-provisioner` | Credencial Jenkins de archivo, privada, para crear namespaces de instalaciones y administrar sus recursos |
| `PROVISION_SECRET_ROOT` | Directorio privado del agente, fuera del workspace/builds, con fuentes por namespace |
| `DIRECTORY_NOTIFY_URL` | URL HTTPS configurada por el administrador del job; no parámetro elegible por quien ejecuta |
| `directory-provisioner-token` | Archivo privado de Jenkins con token para el receptor; se vincula solo cuando hay URL |
| `DIRECTORY_NOTIFY_CA` | CA opcional para el receptor, manteniendo validación TLS |

El kubeconfig de un deployer limitado a `empresa-demo` no basta para crear otras
empresas. Revisar permisos del aprovisionador con Plataforma; no conceder esas
capacidades a Pods de aplicaciones. RBAC por sí solo no restringe `create namespace`
por prefijo: usar la admisión y permisos definidos para el clúster destino.
La identidad de descarga GHCR debe ser de solo lectura, separada de `ghcr-push`.
Proteger los agentes Jenkins frente a otros jobs que compartan usuario/sistema.

## Entrada

Reutiliza `EMPRESA`, `SUBDOMINIO`, `AMBIENTE`, `BASE_DOMAIN`, `KUBE_CONTEXT`,
`IMAGE_TAG`, `TENANT_VALUES` y `ALTA_VERIFICADA=1` de
[alta manual](../../../docs/runbooks/alta-empresa.md). Añade:

- `REQUEST_ID`: UUID canónico de la solicitud verificada; conservar en reintentos.
- `RETRY=1`: reintento explícito después de revisar un fallo.
- `TENANT_PLAN_ONLY=1`: render y validación sin acceso al clúster.

El disparo admitido por esta entrega es el job parametrizado de Jenkins. La marca
ALTA_VERIFICADA es una declaración del operador autorizado, no una implementación
de verificación pública de correo. Un futuro disparo desde el directorio debe
aportar esa evidencia desde su propio flujo; el controlador no consulta una API
de registro que aún no existe.

Comandos equivalentes desde la raíz, con parámetros reales exportados o pasados
a Make (no incluir secretos en sus argumentos):

```bash
make tenant-provision-check
TENANT_PLAN_ONLY=1 make tenant-provision
TENANT_PLAN_ONLY=0 make tenant-provision
```

El runner directo conserva códigos: `0` listo con entregas confirmadas, `1` fallo
o bloqueo, `2` infraestructura lista con notificación pendiente. Make convierte
fallos de recetas a su propio código; Jenkins ejecuta el mismo runner directamente
para distinguir `2` como UNSTABLE. No se usan parámetros secretos en Groovy/shell.

## Estado, propiedad y recuperación

Namespace/release `<empresa>-<ambiente>` y `global.tenantId` conservando la empresa.
El controlador crea el namespace con etiquetas de empresa, ambiente y solicitud.
Rechaza namespaces ajenos, incluso si tienen el nombre esperado.

`tenant-provision-state` es un ConfigMap con metadatos de control, nunca valores
secretos: huella del manifiesto, fase, intento, duración, estado y outbox. El Lease
`tenant-provision-lock` excluye ejecuciones simultáneas mediante resourceVersion.
El bloqueo se libera por CAS; no se elimina ni se toma por vencimiento automático.
Un proceso terminado abruptamente puede dejarlo ocupado: comprobar que no queda
ningún Helm/runner activo antes de una recuperación revisada por el operador.
No borrar bloqueos o registros a ciegas.

Secuencia: validar → namespace/bloqueo → registrar → preparar Secrets → instalar
o recuperar → verificar rollouts/migraciones/defaults → `ready` → notificar.
Los valores públicos se validan y fotografían temporalmente, igual que en #359.
Las migraciones y defaults existentes ocurren en initContainers; se deshabilitan
los hooks demo y no se ejecuta `--reset`. No se crean datos de negocio de ejemplo.

En un reintento se exige la misma solicitud/configuración. Se comprueban etiquetas
de procedencia del release mediante el selector del almacenamiento Helm y la
huella de su manifiesto, no solo el nombre. Un release `deployed` se verifica sin
actualizarlo; uno `failed` puede recuperarse con RETRY=1 mediante `helm upgrade`.
Los estados `pending-*`, recursos sin release, una instalación sin registro o un
release desaparecido después de iniciar el alta requieren recuperación manual.
No hay uninstall, borrado de PVC, restauración automática de contraseñas ni adopción.

Un fallo persiste `error`, fase fallida y código sanitizado mientras la API esté
disponible. Si Kubernetes no permite guardar/liberar estado, el job falla y puede
quedar la última fase/bloqueo: revisar Jenkins y el estado antes de reintentar.
No se imprime la salida cruda de Helm, cuerpos HTTP ni excepciones privadas.

## Secretos por instalación

Se generan solo para una instalación nueva y sin recursos anteriores: runtime
Django/PostgreSQL por servicio, RSA privada de Accesos y contraseñas técnicas
conocidas. Se reutilizan las validaciones/lectura privada de #99. Las contraseñas
se codifican en URI; no se pasan por argv, build args, Git ni logs. Su persistencia
es el Secret Kubernetes, protegido y respaldado por los mecanismos del clúster.

Un Secret existente debe pertenecer a la solicitud y contener sus claves. Nunca
se sobrescribe. Si desaparece un Secret de una instalación existente, se detiene
el alta: restaurar su valor original desde respaldo privado antes de continuar.
Cambiar un Secret no cambia la contraseña del rol PostgreSQL de un PVC inicializado.

Para credenciales externas (registro, SMTP, TLS/broker), suministrar archivos en
`PROVISION_SECRET_ROOT/<namespace>/<nombre-secret>/<clave>`, con directorios 0700,
archivos 0600 y sin enlaces. No se generan credenciales ficticias de proveedores.
Runtime también admite `<nombre-secret>.env` privado con el formato literal de
#99; los ejemplos versionados siguen vacíos. Revisar que los destinos de BD y
las fuentes correspondan al servicio y ambiente. No archivar fuentes, kubeconfig
o workspace completo. La API recibe material secreto por stdin, capturado en
memoria privada; nunca se publica su JSON/base64.

## Notificación durable: interfaz propuesta

El gateway revisado todavía no implementa un receptor interno de resultados.
La siguiente interfaz es una **propuesta**, no un endpoint acordado/publicado.
Configurar una URL concreta solo cuando exista receptor compatible autenticado.

Se envía POST JSON con `schema_version=1`, `event_id`, `request_id`, `sequence`,
`tenant_id`, `environment`, `namespace`, `host`, `image_tag`, `status`, `stage` y
`duration_seconds`. Estados internos: `provisioning`, `ready`, `error`; `ready`
significa infraestructura disponible y no añade un estado al OpenAPI público.
El receptor debe integrar esos resultados con el flujo de administrador de #350
antes de informar una empresa activa.

Autenticación Bearer desde archivo privado; `Idempotency-Key=event_id`. El receptor
debe deduplicar eventos y respetar su secuencia por solicitud. Solo se retira un
evento del outbox con HTTP 200 y JSON `{accepted: true, event_id, request_id}`
coincidentes. Un 2xx genérico no cuenta como confirmación. Se rechazan redirecciones,
userinfo/query en URL, TLS inválido y respuestas mayores de 8KiB; no se heredan
proxies HTTP. Timeout de 10s por entrega; el primer fallo conserva la cola.

No hay daemon de reenvío: repetir la misma solicitud lista vuelve a intentar
entregas sin reinstalar. La cola admite hasta 64 eventos y bloquea nuevos intentos
antes de agotarse, conservando lo pendiente. Un ACK perdido puede repetir un
evento; el receptor debe ser idempotente. HTTP solo se permite para fixtures de
loopback mediante flag explícito; Jenkins fuerza ese permiso desactivado.

## Validación y límites

`make tenant-provision-check` ejecuta pruebas sin clúster: reintentos, conservación
de Secret, pérdida de release/credencial, procedencia, deriva de manifiesto,
exclusión/CAS, outbox y transporte HTTP controlado con ACK/proxy/redirección.

La meta de diez minutos es orientativa. Registrar duración real del stack completo
en el destino, incluyendo preparación, imágenes y readiness; tiempos de fixtures
no acreditan esa meta para los servicios reales. La validación del CNI y permisos
compartidos continúa siendo operativa. El job Jenkins y la entrega al directorio
real requieren configuración y ejecución; no se declaran probados con un receptor
controlado ni se cierra #349 por disponer de este código.

Evidencia local del 2 de diciembre de 2026: once pruebas unitarias y de transporte
controlado pasaron. En kind 0.26.0/Kubernetes 1.32.0 con Helm 3.16.4 sobre Podman,
se aprovisionaron dos instalaciones consecutivas de transporte con PostgreSQL 16.
Una instalación se forzó a fallar por timeout y su recuperación conservó los
valores y UID del Secret. Repetirla no cambió la revisión Helm y la tabla de
defaults de prueba mantuvo una fila por empresa. Perder un Secret de BD bloqueó
el controlador hasta restaurarlo privadamente. Un receptor loopback confirmó
nueve eventos del outbox. Los intentos exitosos medidos fueron 10,579s y 18,578s;
no son tiempos del stack Django completo ni acreditan su meta de diez minutos.
El render canónico se probó solo en composición privada con #351/#359. No se
ejecutó el Jenkinsfile en Jenkins ni se notificó al gateway real. Recursos y
clúster de prueba retirados; fuentes, respuestas y credenciales no versionadas.

## Verificación del job real (#349)

El pipeline comprueba uv y las herramientas del agente y fija Python 3.12 para
el runner. Conserva el target de Make existente, que ya prepara PyYAML mediante
uv. Requiere uv, Make, Helm, kubectl y OpenSSL; instalar solo herramientas ausentes.

`tests/run_provisioning_e2e.py` dispara un job existente y comprueba su resultado
contra el estado persistido de Kubernetes. Usar solo un laboratorio de testing
autorizado, con job/agente propios; no configura Jenkins ni altera `casc.yaml`.
La preparación de clúster, imágenes, credenciales y solicitudes es externa al repo.

Preparar directorio privado 0700 y archivos regulares 0600:

- Autenticación Jenkins: JSON con `username` y `password`; no usar credenciales
  en URL ni argumentos. HTTP se permite únicamente para Jenkins en loopback.
- Parámetros: JSON con los once nombres exactos del pipeline; cadenas y booleanos,
  `AMBIENTE=testing`, contexto explícito e `IMAGE_TAG` igual al SHA probado.
  Las credenciales de Kubernetes/administrador/SMTP siguen en Jenkins, no aquí.
- Salida: ruta nueva en directorio privado. Solo incluye resultados, tiempos,
  metadatos de recursos y revisiones; no incluye valores de Secrets ni consola.

```bash
python3 platform/deploy/cluster/tests/run_provisioning_e2e.py \
  --jenkins-url http://localhost:8090 --job provision-349 \
  --auth-file "$AUTH_FILE" --parameters-file "$PARAMETERS_FILE" \
  --context "$KUBE_CONTEXT" --source-sha "$IMAGE_TAG" \
  --expect ready --output "$RECEIPT_FILE"
```

Secuencia crítica: alta A; fallo controlado de B; recuperación de B con la misma
solicitud y `RETRY=true`; replay de una solicitud lista. Para el fallo, añadir una
ResourceQuota temporal que prohíba Services exclusivamente en el namespace de B,
propiedad de esa solicitud. Retirar solo esa cuota antes de reintentar. No usar
una imagen defectuosa y luego cambiar la configuración: dejaría de ser el mismo
intento. El ejecutor no crea, elimina ni modifica recursos Kubernetes.

Usar `--expect error` en el build fallido; `--baseline` con su recibo al recuperar
B para comparar UID/resourceVersion de Secrets y UID de PVC existentes. En el
replay añadir `--baseline` y `--replay`: tampoco puede cambiar la revisión Helm.
Conservar los otros parámetros y el mismo SHA; cada ejecución usa una salida nueva.

Un alta lista sin receptor produce `UNSTABLE` y conserva el outbox; un fallo de
instalación produce `FAILURE`. `SUCCESS` requiere outbox vacío. Para `ready` se
comprueban seis API, initContainers de migración completos y todos los Deployments
listos. Esto no acredita aceptación del directorio, activación o APIs de negocio:
esas evidencias se registran por separado. Nunca sustituir el receptor ausente por
un ACK ficticio ni cerrar #349 por un resultado local.

### Evidencia del job real — 5 de diciembre de 2026

Se ejecutó el pipeline en Jenkins 2.580.2 LTS (`localhost:8090`), con controlador,
agente y kind exclusivos. Fuentes e imágenes locales de las seis API y frontend:
`c609c4109e33842214c9563ed4dfdee1f087842f`. Los archivos ejecutables del pipeline y
verificador de esta revisión conservan los mismos blobs. Se reutilizaron Podman,
Python 3.12, kind 0.26.0/Kubernetes 1.32.0, Helm 3.16.4 y kubectl 1.31.4; el
laboratorio instaló Calico 3.30.3 y Traefik con chart 34.3.0. No se usaron clústeres,
jobs o credenciales compartidos ni se modificó `casc.yaml`.

| Ejecución | Jenkins | Estado durable | Job (s) | Disparo a recibo (s) |
| --- | --- | --- | ---: | ---: |
| Alta A, build 1 | UNSTABLE | ready, intento 1 | 446,625 | 493,607 |
| B con cuota que impide Services, build 2 | FAILURE | error en install, intento 1 | 14,638 | 27,191 |
| Recuperación B, build 3 | UNSTABLE | ready, intento 2 | 315,163 | 351,688 |
| Replay A, build 4 | UNSTABLE | ready, intento 2 | 15,899 | 27,636 |

En ambas instalaciones: seis API y seis PostgreSQL listos, migraciones completas,
workers conservados y `migrate --check` correcto en los doce procesos de API.
Se contrastaron los ID de imagen de aplicación e initContainer con las imágenes
construidas. Eventos ejecutó `seed_defaults`: cuatro SLA y una política de
recurrencia por empresa. Los initContainers no ejecutaron `seed_demo` ni `--reset`.
No hubo UID de Secret/PVC compartidos entre empresas. La recuperación conservó
UID/resourceVersion de los Secrets y UID de los PVC anteriores; el replay también
conservó la revisión Helm. Las treinta pruebas críticas de aprovisionamiento,
instalador y administrador pasaron; no se repitieron suites de negocio ajenas.

Se reutilizó el flujo integrado de #350: un mensaje Mailpit por empresa; Chromium
y Playwright 1.65.1 verificaron activación 204, login y `/me` 200, reutilización y
token desconocido 400, y limpieza del fragmento. El ensayo HTTPS usó certificados
privados del laboratorio: se verificaron CA/hostname y se fijó su clave pública
en Chromium, sin instalar confianza global ni guardar trazas o credenciales.

**Condiciones del ensayo:** imágenes precargadas, frontend y almacenamiento
preparados por el operador. kind usó almacenamiento local; los PVC de backups
requirieron consumidores temporales en A y selección de nodo en B. Se conservaron
backups y workers del chart. Antes de otra alta, preparar volúmenes compatibles
con `helm --wait`: los PVC de un CronJob con `WaitForFirstConsumer` no se enlazan
hasta tener consumidor, y `Immediate` requiere soporte real del provisionador.
También se configuraron la clase Traefik esperada, ExternalName y certificados.
Estas condiciones e intervenciones son preparación de infraestructura; los tiempos
anteriores incluyen las esperas del job, pero no construcción de imágenes ni
creación del clúster. No acreditan la meta completa desde un entorno frío ni un
alta sin intervención sobre un clúster que carezca de esas dependencias.

El directorio real no recibió notificaciones: A conservó dos eventos y B cuatro.
No se configuró un receptor ficticio ni se declaró SUCCESS. Falta acordar y
comprobar receptor autenticado, ACK durable, orden/deduplicación y actualización
real de empresa/errores. #349 sigue pendiente; no equivale a empresa activa o Done.
Los recibos privados permanecen fuera de Git; solo se publica este resumen.
