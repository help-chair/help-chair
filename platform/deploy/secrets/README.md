# Secretos externos por empresa y ambiente — #99

`manage.py` usa Python 3 (biblioteca estándar) y `kubectl`. Ejecutar desde WSL/Linux
con kubeconfig privado y permisos únicamente sobre el namespace de destino.
No lee automáticamente ningún `.env`, no evalúa shell ni interpola sus valores.
No usar `set -x`, capturas de terminal ni logs de nivel debug durante operaciones.

## Separación

| Dato | Empresa A testing | Empresa A producción |
|---|---|---|
| `global.tenantId` / claim de empresa | `empresa-a` | `empresa-a` |
| Namespace y release | `empresa-a-testing` | `empresa-a-production` |
| Host explícito del ingress | `empresa-a.testing.help-chair.com` | `empresa-a.help-chair.com` |
| Secrets y PVC | Exclusivos de testing | Exclusivos de producción |

Son nombres ilustrativos, no instalaciones existentes. El namespace separa los
objetos, pero no sustituye NetworkPolicy, RBAC, cuotas ni separación de clústeres:
esas políticas se completan en #351. Un token de empresa no distingue por sí solo
ambientes: mantener distintos emisores/audiencias o claves y rutas, según el
contrato de Accesos. No reutilizar la clave de firma JWT entre ambientes.
`global.tenantId` conserva la identidad de negocio; no añadirle el ambiente.
La convención antigua namespace=tenantId solo sirve para un ambiente por clúster.

## Inventario y creación

Antes de crear, declarar contexto, empresa, ambiente y namespace; el script exige
namespace `<empresa>-<ambiente>`. El operador crea previamente ese namespace con
el procedimiento de Plataforma. No opera en el contexto implícito de kubectl.

| Perfil | Servicio | Secret creado | Claves requeridas |
|---|---|---|---|
| runtime | Cada backend con BD | `<servicio>-secret` | SECRET_KEY, POSTGRES_PASSWORD, DATABASE_URL |
| jwt | Solo access | access-jwt | JWT_PRIVATE_KEY |
| smtp | Cada emisor de correo | `<servicio>-smtp` | EMAIL_HOST_USER, EMAIL_HOST_PASSWORD |
| password | `service-account` o `demo-admin` | Nombre indicado en `--service` | PASSWORD |

Guardar las fuentes fuera de Git y del contexto de build, separadas por
empresa/ambiente/servicio. Directorios 0700 y archivos 0600. En Windows las ACL
deben limitarse al propietario; ejecutar desde el filesystem Linux de WSL permite
comprobar los permisos POSIX. No almacenar los archivos privados en `/mnt/c` si
los permisos no pueden restringirse. `.env.example` contiene solo claves vacías.

Ejemplo de comando (solo nombres y rutas; completar las variables de metadatos):

```bash
python3 platform/deploy/secrets/manage.py \
  --context "$CONTEXT" --tenant "$TENANT" --environment "$ENVIRONMENT" \
  --namespace "$NS" --service problems --profile runtime \
  --env-file "$HOME/.config/help-chair/$TENANT/$ENVIRONMENT/problems.env" \
  --validate-only
```

Quitar `--validate-only` para crear realmente. El archivo admite líneas
`NOMBRE=valor literal`, comentarios completos y blancos; no comillas, `export`,
escapes ni claves extra. DATABASE_URL debe apuntar a `<servicio>-db:5432` y su
contraseña URI decodificada debe coincidir con POSTGRES_PASSWORD. Codificar
caracteres especiales de usuario/contraseña; nunca imprimir la URL.

Para JWT usar `--service access --profile jwt --directory RUTA_PRIVADA`, con un
archivo `JWT_PRIVATE_KEY` que contenga el PEM multilínea. Validar antes con
`openssl pkey -in RUTA_PRIVADA/JWT_PRIVATE_KEY -check -noout`, descartando salida;
no se genera ni se rota una clave automáticamente. El perfil SMTP usa su propio
archivo privado con las claves de `smtp.env.example`. El script no configura ni
contacta al proveedor SMTP, ni verifica criptografía: estas comprobaciones son
parte obligatoria de la preparación operativa.

El script entrega el JSON secreto a kubectl por stdin y captura sus respuestas:
no imprime errores que puedan repetir credenciales ni usa `--from-literal`.
No usa `kubectl apply`, evitando la copia en `last-applied-configuration`.
Repetir con los mismos datos no escribe; valores distintos requieren rotación.
No adopta Secrets sin sus etiquetas ni los administrados por Helm.

## Integración Helm

Crear todos los Secrets de los servicios habilitados antes de instalar. Usar
`secrets.create=false` y `defaults.externalRuntimeSecret=true` para evitar
credenciales en los manifiestos del release y exigir DATABASE_URL externa en
todos los backends. Problems/Knowledge ya usan ese modo. Mantener únicamente
nombres de referencias y configuración pública en los archivos values.

```bash
helm upgrade --install "$NS" platform/deploy/helm/stack \
  --kube-context "$CONTEXT" --namespace "$NS" \
  -f "platform/deploy/helm/stack/values-$ENVIRONMENT.yaml" \
  --set global.tenantId="$TENANT" --set global.imageTag="$IMAGE_TAG" \
  --set ingress.host="$HOST" \
  --set secrets.create=false --set defaults.externalRuntimeSecret=true
```

Accesos mantiene la referencia access-jwt, nunca inyectada en otros servicios.
Los verificadores usan JWKS público. `SECRET_KEY` de Django es independiente.
Para SMTP u otra credencial adicional el chart acepta referencias explícitas:

```yaml
serviceOverrides:
  access:
    secretEnv:
      - {name: EMAIL_HOST_USER, secret: access-smtp, key: EMAIL_HOST_USER}
      - {name: EMAIL_HOST_PASSWORD, secret: access-smtp, key: EMAIL_HOST_PASSWORD}
```

Las referencias `secretEnv` no activan SMTP por sí solas. Accesos ya consume
`EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`,
`EMAIL_USE_SSL` y `DEFAULT_FROM_EMAIL`; su responsable acuerda TLS/remitente y
configura únicamente las variables públicas necesarias. Mailpit sin autenticación
no requiere credenciales ficticias. El envío local comprobado en #350/#349 no
acredita credenciales ni rotación de un proveedor autenticado. El chart rechaza
claves sensibles conocidas en `env`; esto no sustituye revisar valores arbitrarios.
Las identidades broker mTLS existentes continúan en sus Secrets externos propios.

`service-account:PASSWORD` y `demo-admin:PASSWORD` son referencias legadas del
chart; deben aprovisionarse privadamente con el perfil password antes de habilitar
sus consumidores o seeds. No migrar identidades existentes automáticamente.
No crear ni imprimir contraseñas demo en producción.

## Instalaciones existentes

No cambiar de golpe `secrets.create` en un release existente: inventariar nombres,
propietario Helm, claves y consumidores sin volcar valores. Con backup privado y
ventana de mantenimiento, conservar las credenciales vigentes y sus PVC; separar
la gestión Helm del Secret mediante un procedimiento revisado de migración.
El script rechaza adopción automática. No reinstalar PostgreSQL ni borrar PVC
para resolver un conflicto de credenciales. Los scripts legados que generan
Secrets o muestran contraseñas no forman parte de este flujo seguro.

## Rotación y recuperación

1. Identificar namespace, consumidores (API, workers, init y jobs), vencimiento y
   respaldo privado de los valores vigentes. Detener tareas programadas durante
   la ventana si no toleran el cambio; registrar solo nombres y fecha.
2. Preparar y validar la nueva fuente privada. Obtener exclusivamente
   `metadata.resourceVersion` del Secret con kubectl, sin `-o yaml` ni datos.
3. Ejecutar el comando de creación con `--rotate --resource-version "$VERSION"`.
   La versión evita sobrescribir un cambio concurrente. No hay rollback automático.
4. Reiniciar **todos** los Deployments consumidores y comprobar rollout, readiness
   y una operación autenticada. Jobs activos conservan su entorno: esperar a que
   terminen o detenerlos/recrearlos de forma controlada. No borrar jobs a ciegas.
5. Si falla, restaurar coherentemente la credencial en proveedor/BD y Secret,
   usando la versión actual y el respaldo privado; reiniciar y verificar otra vez.
   Retirar material anterior solo después del resultado satisfactorio.

Casos obligatorios:

- **PostgreSQL:** actualizar el Secret no modifica el rol SQL de un volumen
  inicializado. En ventana de mantenimiento detener consumidores, cambiar el rol
  mediante una sesión administrativa segura sin SQL/contraseña en logs, historial
  ni argv; actualizar conjuntamente POSTGRES_PASSWORD y DATABASE_URL, reiniciar
  consumidores y comprobar datos persistidos. Un rollback restaura ambos lados.
  No ejecutar comandos SQL improvisados desde el script genérico.
- **JWT:** Accesos publica una sola clave JWKS y verifica los refresh con la clave
  actual. No existe solapamiento demostrado: una rotación puede invalidar sesiones
  y requerir nuevo login. Problems y Knowledge conservan caché por proceso de
  300 segundos y limitan renovaciones a intervalos de 10 segundos. Comprobar
  verificadores con caché previa y procesos nuevos, tokens anteriores/nuevos,
  refresh y caducidad de caché. Registrar solo resultados, sin claves/tokens/cookies.
  Continuidad sin nuevo login requiere soporte del propietario de Accesos; esta
  contribución no modifica su servicio ni rota sus credenciales.
- **Django SECRET_KEY:** revisar sesiones/firmas y prever invalidación; no asumir
  soporte de claves anteriores ni rotarla a la vez que JWT sin necesidad.
- **SMTP:** crear credencial nueva en proveedor, cambiar Secret/reiniciar y enviar
  mensaje de prueba; revocar la anterior después. Respetar TLS y cuotas reales.

## Jenkins y evidencia de aceptación

`casc.yaml` queda intacto. `github-readonly`, `ghcr-push`, `kubeconfig-deployer` y
la clave de infraestructura son credenciales CI privadas, no Secrets de runtime.
El clúster utiliza otra identidad GHCR de solo lectura (`ghcr-pull`); no reutilizar
su token de publicación. No dar a las aplicaciones el kubeconfig de Jenkins.
Limitar el deployer por namespace; el endurecimiento RBAC global corresponde a #351.
No extraer valores de GitHub ni copiarlos a values. Secrets son base64, no cifrado:
verificar RBAC, cifrado en reposo del clúster y protección de backups.

Prueba local: `python3 -m unittest discover -s platform/deploy/secrets/tests -v`.
Validación del 2 de diciembre de 2026: 11 pruebas unitarias, Ruff y Helm lint.
En kind 0.26.0 / Kubernetes 1.32.0 se crearon Secrets en dos namespaces aislados,
se comprobó idempotencia, rechazo de versión antigua y rotación sin modificar
el otro ambiente. PostgreSQL 16-alpine permitió cambiar rol y Secret, reemplazar
el Pod, autenticar por TCP y conservar una fila en su PVC. El render de Helm
comprobó referencias SMTP, ausencia de Secrets generados en modo externo y rechazo
de cuatro claves sensibles en ConfigMap. Material y namespaces efímeros retirados.

Para aceptación operativa faltan arranque y rotación de consumidores Django/JWT
reales y SMTP del proveedor, y verificar el alcance de credenciales Jenkins/GHCR
en el entorno compartido. Ensayos posteriores de #350/#349 comprobaron correo
local con Mailpit, activación y login; no SMTP autenticado ni su rotación.
La rotación real de JWT/refresh sigue pendiente del propietario de Accesos.
Registrar contexto/namespace, nombres,
claves presentes y resultado, nunca datos/base64 ni exportaciones de Secrets.
Las pruebas locales no sustituyen esas comprobaciones del entorno compartido.

## Comprobaciones locales propias — 6 de diciembre de 2026

Sobre instancias exclusivas de Problems/PR536 y Knowledge/PR537, con Accesos
sin modificar y PostgreSQL independiente, se comprobaron cuatro operaciones:
rotación individual de SECRET_KEY y de contraseña del rol/DSN PostgreSQL en cada
servicio. Tras cada reinicio, readiness y consulta autenticada devolvieron200 y
conservaron el problema/artículo de ensayo. Los secretos se administraron desde
archivos privados0600; ningún valor se pasó como argumento ni se registró.

El recorrido reutilizó el laboratorio de identidad #255 y evitó duplicar sus
18 comprobaciones. Contenedores y material privado fueron retirados. Son pruebas
del consumo runtime propio, no una ejecución del gestor Kubernetes contra la VM,
ni evidencia de rotación JWT/SMTP ajenos, segregación efectiva de credenciales CI
o rollback ante fallos. Esas comprobaciones del destino siguen pendientes y #99
permanece abierta. No se modifica casc.yaml ni configuración de otros equipos.

Referencias: [Secrets Kubernetes](https://kubernetes.io/docs/concepts/configuration/secret/)
y [buenas prácticas](https://kubernetes.io/docs/concepts/security/secrets-good-practices/).
