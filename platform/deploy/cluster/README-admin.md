# Administrador inicial y activación (#350)

El controlador de #349 puede invitar al primer administrador después de que el
stack esté `ready`. Usa la API interna de Accesos existente: no importa sus modelos
ni consulta su base de datos. La cuenta nace invitada, sin contraseña definitiva;
Accesos emite un token con caducidad y conserva su hash. El usuario establece su
contraseña en la pantalla de activación del frontend.

## Fuentes privadas y ejecución

Requiere las herramientas y permisos de [aprovisionamiento](README-provisioning.md),
además de `get/create/replace` de Secrets y `create` de `pods/exec` en el namespace
autorizado. El runner ejecuta Python dentro de Accesos; no se expone `/internal/`
en el ingress. Reservar este permiso a Plataforma, no a las cuentas de lectura.

Preparar fuera del checkout dos archivos regulares, sin enlaces, modo 0600 y
directorio 0700. No copiarlos a imágenes, artefactos ni evidencias:

| Fuente | Contenido |
| --- | --- |
| `ADMIN_REQUEST_FILE` | JSON con exactamente `nombre`, `correo` y `host`: identidad del registro verificado y dominio DNS de la empresa, sin esquema ni puerto |
| `ADMIN_SMTP_FILE` | Formato literal `CLAVE=valor`, sin comillas ni expansión; nombres en [admin-smtp.env.example](admin-smtp.env.example) |

SMTP requiere `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY` y `MAIL_FROM`. `SMTP_USER`
y `SMTP_PASSWORD` se suministran juntos cuando el proveedor requiere autenticación.
`SMTP_SECURITY` admite `ssl` o `starttls`; `plain` solamente en testing aislado.
Para Mailpit interno se usan su nombre de Service y puerto SMTP, no el puerto web.
En producción se exige ingress TLS y SMTP TLS con validación de certificado.
El proveedor SMTP debe ser alcanzable según la NetworkPolicy autorizada.

Con el resto de variables del runbook de #349 ya configuradas:

```bash
export INITIALIZE_ADMIN=1
# ADMIN_REQUEST_FILE y ADMIN_SMTP_FILE apuntan a las fuentes privadas anteriores.
make tenant-provision
```

El chart inyecta `PROVISIONER_TOKEN` exclusivamente a Accesos mediante la referencia
`access-provisioner/PASSWORD`. #349 genera ese Secret para el alta nueva y conserva
su valor en reintentos; nunca se declara un token literal en values. Las sondas
usan el Host de la empresa, incluido en `ALLOWED_HOSTS`, sin depender de la IP del pod.
El ConfigMap añade también el nombre DNS del propio servicio a sus hosts válidos
para las consultas internas (por ejemplo, JWKS a Accesos), sin permitir `*`.

Para repetir únicamente la invitación tras un fallo SMTP, conservar `EMPRESA`,
`AMBIENTE`, `KUBE_CONTEXT`, `REQUEST_ID` y ambas fuentes y ejecutar:

```bash
make tenant-admin-initialize
```

Comprueba propiedad del namespace/solicitud, huella del release, estado ready,
host del ingress y referencia secreta del Deployment. Usa el Lease de #349;
no ejecutar otro aprovisionador mientras esté ocupado.

En Jenkins, `INITIALIZE_ADMIN` activa dos credenciales de tipo **Secret file**:
`tenant-admin-request` y `tenant-admin-smtp`. Deben corresponder a la solicitud
en ejecución, con acceso restringido al job y sin ejecuciones concurrentes.
No seleccionar el flag para otra empresa con el archivo de un registro anterior.
`kubeconfig-provisioner` y la notificación al directorio conservan su configuración.
No se modifica `casc.yaml` ni se publican credenciales en la configuración del job.

## Entrega, reintentos y recuperación

`admin-invitation` es un Secret privado con etiquetas de empresa/ambiente/solicitud:

| Estado | Comportamiento |
| --- | --- |
| `creating` | Persistido antes del POST. Una respuesta perdida o un 409 exige recuperación con Accesos; no se crea otro usuario ni se interpreta el conflicto como correo entregado |
| `pending` | Guarda temporalmente token, caducidad, destinatario y Message-ID. Si SMTP falla, reintenta el mismo enlace; no vuelve a llamar al bootstrap |
| `sent` | SMTP confirmó aceptación. Reemplaza el contenido por un recibo sin token, nombre o correo; repetir no vuelve a enviar |

SMTP aceptado no garantiza entrega a una bandeja externa. Si se pierde el ACK de
SMTP puede repetirse el mismo mensaje; no se promete entrega exactamente una vez.
Una invitación caducada requiere recuperación/reemisión autorizada por Accesos;
no se cambia su fecha, reconstruye el token ni consulta su BD desde Plataforma.
No borrar el Secret o el Lease para forzar otra creación. Si se pierde el estado
privado, detenerse y recuperar respaldos/procedimiento con Accesos.

El Secret pendiente contiene una credencial válida: aplicar RBAC mínimo, cifrado
de Secrets en reposo y política privada de respaldos/retención. Tras aceptación
solo queda el recibo. Un pendiente expirado requiere retiro mediante procedimiento
operativo revisado; el runner no es un recolector automático de datos privados.

## Compatibilidad y comprobación

El enlace usa `/activar#token=…`: el fragmento no se transmite en peticiones HTTP.
**Antes de habilitar la invitación, desplegar el frontend que lee el fragmento**,
conserva compatibilidad con enlaces antiguos y limpia la URL al abrir la pantalla.
Las rutas y cuerpos de la API de Accesos no cambian. La recepción del correo no
declara activa la empresa en el directorio público; su conciliación sigue siendo
responsabilidad del receptor del flujo de registro.

```bash
make tenant-admin-check tenant-provision-check tenant-create-check
```

Las pruebas críticas cubren reintento SMTP, no duplicación de bootstrap, recibo
sin token, conflicto ambiguo, host/disponibilidad, caducidad y TLS en producción.
Para acreditar el flujo funcional usar un stack real: localizar el mensaje en
Mailpit privadamente, activar desde su subdominio, iniciar sesión y comprobar el
rechazo al reutilizar el enlace. No publicar enlace, contraseña, cuerpo del correo,
JWT, capturas con credenciales ni logs crudos. Registrar solamente resultados,
versiones, fechas y límites de la prueba en el PR.

## Evidencia local — 3 de diciembre de 2026

En kind 0.26.0/Kubernetes 1.32.0 sobre Podman, Helm 3.16.4 y Calico 3.30.3,
un stack real quedó ready: seis API Django, seis PostgreSQL, cinco procesos de
fondo, NATS 2.11 y Mailpit 1.22.0. El alta y aceptación SMTP tardaron 51,319 s con
imágenes ya cargadas. Las fuentes de las seis API corresponden a develop
`7ae364ad26a35ee98ce998bca9bb80895698c4a8`; para construir Eventos se proporcionó
`ALLOWED_HOSTS=localhost` público durante collectstatic, sin cambiar su código.

Con Chromium/Playwright y el frontend candidato compatible, Mailpit recibió un
mensaje; la activación devolvió 204, el login y `/me` devolvieron 200. Reutilizar
el enlace y enviar un token desconocido devolvieron 400. Se comprobó la limpieza
de la URL. El puerto del alias frontend se corrigió durante esta prueba; la
regresión de render comprueba su presencia en el chart final. No hubo imágenes
publicadas, correo externo, trazas del navegador ni credenciales versionadas.

Esto acredita el flujo local; no una ejecución en Jenkins ni entrega SMTP real
en producción. La notificación al directorio quedó pendiente porque el ensayo
no configuró un receptor. Habilitar la opción en un entorno compartido requiere
integrar/desplegar también la contribución de frontend y configurar sus fuentes
privadas autorizadas. Las siete pruebas de administrador/render y las veinte
regresiones de instalador/aprovisionador pasaron localmente.
