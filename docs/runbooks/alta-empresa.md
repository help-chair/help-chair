# Alta manual de empresa — alternativa #359

Usar cuando el aprovisionamiento automático de #349 no esté disponible. Este
procedimiento sustituye la instalación automática, no la verificación del correo,
el control de cupo, la creación del administrador ni su activación.

## Preparación y comprobación humana

- [ ] Solicitud identificada; correo verificado y subdominio reservado para esa
  empresa. Si el directorio aún no funciona, registrar esas comprobaciones en el
  expediente privado de alta; no inventar llamadas a una API todavía inexistente.
- [ ] Cupo/capacidad disponibles; contexto y ambiente correctos. El operador tiene
  permisos para leer el namespace preparado y administrar recursos en él; no
  necesita ni debe conceder acceso a las aplicaciones sobre otros namespaces.
- [ ] DNS del subdominio, ingress, TLS y frontend global preparados. La URL de la
  interfaz requiere `frontend.externalName` real en los valores de la instalación.
- [ ] Imágenes de los servicios publicadas con el SHA seleccionado; si son privadas,
  Secret de descarga GHCR de solo lectura y `global.imagePullSecrets` configurados.
- [ ] #99 integrado: Secrets por servicio y ambiente preparados fuera de Helm.
- [ ] #351 integrado: chart con aislamiento Ingress/Egress y cuotas. Comprobar el
  CNI y las excepciones reales de DNS/ingress/gateway/aprovisionador/SMTP antes de
  instalar. El comando rechaza un chart que todavía no incluya esa protección.

Dependencias de ejecución: Linux/WSL, Python 3 + PyYAML, Helm 3 y kubectl.
No se modifica Jenkins `casc.yaml` ni se necesitan credenciales de publicación.

## Parámetros

| Variable | Contenido |
|---|---|
| `EMPRESA` | Identificador de negocio, admitiendo UUID en minúsculas; no el nombre comercial |
| `SUBDOMINIO` | Etiqueta DNS de 3–30 caracteres, minúsculas; no reservada |
| `AMBIENTE` | `testing` o `production`, obligatorio |
| `BASE_DOMAIN` | Dominio de ese ambiente, sin protocolo, ruta ni puerto |
| `KUBE_CONTEXT` | Contexto explícito del clúster destino |
| `IMAGE_TAG` | SHA completo de 40 caracteres ya publicado |
| `TENANT_VALUES` | Archivo YAML opcional de configuración pública, nunca `.env` |
| `ALTA_VERIFICADA` | `1` solo después de completar las comprobaciones humanas anteriores |
| `TENANT_PLAN_ONLY` | `1` para validar localmente; no consulta el clúster |

Namespace y release se calculan como `<EMPRESA>-<AMBIENTE>`. El host será
`<SUBDOMINIO>.<BASE_DOMAIN>`; `global.tenantId` conserva únicamente `EMPRESA`.
Empresa A en testing y producción debe tener distintos namespaces, hosts, Secrets
y volúmenes. Mantener distintos dominios por ambiente y claves JWT independientes.

El operador prepara primero el namespace y sus Secrets siguiendo
[la guía de #99](../../platform/deploy/secrets/README.md). El instalador no crea ni
adopta namespaces automáticamente y no almacena valores secretos en values.
Por ejemplo, una referencia pública para el token interno de Accesos es:

```yaml
serviceOverrides:
  access:
    secretEnv:
      - {name: PROVISIONER_TOKEN, secret: access-provisioner, key: PASSWORD}
```

El Secret `access-provisioner` se crea privadamente con el perfil `password` de
#99. Sus valores y los tokens de activación nunca pasan por Git, argumentos de
procesos, capturas o logs. También preparar `service-account:PASSWORD`, access-jwt,
Secrets de runtime y cualquier referencia TLS habilitada por el perfil.

El archivo TENANT_VALUES solo contiene configuración pública: clases de ingress,
selectores, certificados referenciados por nombre, excepciones y recursos.
Se rechazan claves sensibles conocidas incluso si el chart no las utiliza; esto
no sustituye la revisión humana de contenido arbitrario ni permite secretos
disfrazados con otros nombres. No usar rutas remotas como archivo de valores.

## Ejecutar

Asignar primero las variables de la tabla con los datos reales del expediente.
El comando usa variables exportadas o pasadas en la llamada a Make:

```bash
TENANT_PLAN_ONLY=1 make tenant-create \
  EMPRESA="$EMPRESA" SUBDOMINIO="$SUBDOMINIO" AMBIENTE="$AMBIENTE" \
  BASE_DOMAIN="$BASE_DOMAIN" KUBE_CONTEXT="$KUBE_CONTEXT" IMAGE_TAG="$IMAGE_TAG" \
  TENANT_VALUES="$TENANT_VALUES" ALTA_VERIFICADA=1
```

Esta validación renderiza el chart y revisa migraciones, referencias y protección;
no acredita disponibilidad de subdominio, imágenes, permisos o credenciales.
Para instalar realmente, repetir con `TENANT_PLAN_ONLY=0`.

Se ejecuta `helm install` con perfil de ambiente, valores públicos y un override
final que fija identidad/host/imágenes, Secrets externos, migraciones y protección,
y deshabilita hooks de datos demo. Espera readiness y jobs con timeout de 15 min.
Después comprueba los rollouts. No usa `upgrade`, `--replace`, `--atomic` ni
`uninstall`. Un fallo conserva los recursos para diagnóstico y recuperación.

Antes de instalar se rechazan releases de cualquier estado, workloads, servicios
y PVC existentes; los Secrets se comprueban por nombre y claves presentes, sin
leer/imprimir sus valores. No se garantiza ausencia de carreras entre operadores:
mantener un único responsable de alta por empresa y evitar aprovisionadores
concurrentes. Helm también rechaza un release que otro proceso haya creado.

## Lista de verificación posterior

- [ ] **Migraciones:** initContainer `migrate` completado para cada API y health
  ready correcto con BD. No basta con ver que existe el Deployment.
- [ ] **Valores iniciales:** Accesos tiene catálogo de roles y cuenta técnica
  configurada; Eventos ejecutó `seed_defaults` (ya incluido en su initCommand).
  No repetirlo con `--reset` ni cargar peticiones, incidentes, problemas o KB demo.
  El comando `seed` de Peticiones también carga ejemplos y no es un catálogo vacío.
- [ ] **Administrador:** llamar al endpoint ya implementado
  `POST /internal/v1/bootstrap-admin` de Accesos desde una vía interna autorizada,
  usando `PROVISIONER_TOKEN` y el nombre/correo de registro. No exponerlo mediante
  ingress, modificar su contrato ni crear un superusuario con contraseña compartida.
  Usar un cliente que lea el secreto de almacenamiento privado y guarde la respuesta
  en un archivo privado 0600, sin imprimir el token ni incluirlo en argumentos.
  Un 409 requiere comprobar el administrador existente; no borrarlo para repetir.
- [ ] **Activación:** entregar por el mecanismo autorizado de #350 el enlace de
  un solo uso, con la caducidad devuelta por Accesos. En testing comprobar Mailpit.
  No sustituirlo por una contraseña definitiva creada por Plataforma. Registrar
  la entrega sin copiar el enlace/token al expediente público o al PR.
- [ ] **Acceso:** el administrador activa su cuenta, inicia sesión en su host y
  accede a su stack. Comprobar frontend/gateway y el aislamiento correspondiente.
- [ ] **Estado:** solo después de completar esos pasos, registrar el alta como
  activa por el procedimiento real del directorio. Este comando no implementa ni
  simula esa transición; si la integración falta, dejar la tarea operativa pendiente.

La salida «Stack instalado» significa infraestructura disponible, no empresa
activada. Automatizar la recepción de solicitudes corresponde a #349; automatizar
administrador y correo corresponde a #350.

## Fallos y recuperación

No repetir a ciegas una instalación fallida. Consultar únicamente metadatos de
`helm status`, Pods, jobs y eventos del namespace con el contexto explícito;
sanitizar cualquier diagnóstico antes de compartirlo. No ejecutar `helm get all`,
`get secret -o yaml`, volcados de entorno ni trazas de comandos con credenciales.

Si el release existe, `tenant-create` se detiene sin cambiarlo. Un responsable
debe decidir la recuperación o actualización revisando su estado y conservando
PVC y Secrets. No genera tokens nuevos, borra administradores ni elimina datos
para reparar fallos. Si falta un Secret o una clave, corregirlo mediante #99.
Un fallo de Helm o timeout termina con código distinto de cero; registrar el
motivo sanitizado en el expediente y no marcar la empresa como activa.

## Validación de la contribución

`make tenant-create-check` ejecuta las regresiones críticas sin clúster. La prueba
de una instalación funcional completa requiere imágenes reales, Secrets privados,
DNS/ingress, SMTP y administrador real; no queda demostrada con fixtures de Helm.

Evidencia local del 2 de diciembre de 2026: nueve regresiones unitarias pasaron.
Helm 3.16.4 y Kubernetes 1.32.0 (kind 0.26.0 sobre Podman) completaron una
instalación de transporte de prueba, su initContainer y readiness. Repetirla
rechazó el release y conservó el UID del Deployment; un PVC previo en otro
namespace también bloqueó el alta y se conservó. En una copia privada del chart
se compuso #351 para validar el render completo sin hooks demo. El checkout base,
todavía sin #351 integrado, rechazó correctamente la ejecución antes de consultar
el clúster. No fue una prueba de las APIs Django, activación, correo ni aislamiento
de red. Clúster, namespaces y material efímero retirados al finalizar.
