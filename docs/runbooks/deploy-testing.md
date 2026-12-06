
# Runbook de despliegue y acceso a testing

## Objetivo

Esta guía explica cómo acceder al entorno testing de Help Chair, desplegar servicios, revisar su estado, consultar logs y regresar a una versión anterior si ocurre algún problema.

La intención es que cualquier integrante autorizado pueda seguir el procedimiento sin depender de una sola persona.

Relacionado con el Issue #101 de Plataforma de Deployment.

## 1. Antes de comenzar

El entorno testing utiliza una máquina virtual de Google Cloud con Kubernetes (k3s).

Para trabajar se necesita:

- Tener acceso autorizado al proyecto de Google Cloud.
- Tener instalados gcloud, kubectl y Helm.
- Contar con el kubeconfig correspondiente.
- Tener una copia actualizada del repositorio.
- Conocer el namespace donde se hará el despliegue.

Los accesos deben solicitarse al equipo de Plataforma. No deben compartirse contraseñas, tokens ni archivos kubeconfig dentro del repositorio.

## 2. Acceso al clúster

Primero hay que iniciar sesión en Google Cloud:

```bash
gcloud auth login
```

Para conectarse a la API de Kubernetes se utiliza un túnel IAP:

```bash
gcloud compute start-iap-tunnel hc-testing 6443 --local-host-port=localhost:6443 --zone us-central1-a
```

El túnel debe permanecer abierto mientras se utiliza kubectl.

En otra terminal se configura el kubeconfig que haya proporcionado Plataforma:

```bash
export KUBECONFIG=/ruta/al/kubeconfig-requests.yaml
```

Se puede comprobar el acceso con:

```bash
kubectl get namespaces
kubectl get pods -A
```

Los integrantes con permisos de solo lectura pueden consultar recursos y logs. Para desplegar o revertir cambios se necesitan permisos adicionales.

## 3. Validación antes de desplegar

Desde la raíz del repositorio se ejecuta:

```bash
make helm-check
```

Este comando revisa los charts de Helm para los ambientes dev, testing y production.

Antes de desplegar también se debe confirmar que la imagen correspondiente ya esté publicada y disponible en GHCR.

No se debe continuar si la validación falla.

## 4. Despliegue en testing

El chart principal está ubicado en:

`platform/deploy/helm/stack/`

El archivo de valores del ambiente es:

`platform/deploy/helm/stack/values-testing.yaml`

Para instalar o actualizar un stack de ejemplo:

```bash
helm upgrade --install empresa-demo platform/deploy/helm/stack \
  -n empresa-demo --create-namespace \
  -f platform/deploy/helm/stack/values-testing.yaml \
  --set global.tenantId=empresa-demo \
  --set global.imageTag="<SHA_PUBLICADO>"
```

Se debe sustituir SHA_PUBLICADO por el identificador de una imagen realmente publicada en GHCR.

Este comando requiere permisos de despliegue y no debe ejecutarse sobre un entorno compartido sin autorización.

## 5. Verificar el despliegue

Después de desplegar, revisar los recursos:

```bash
kubectl -n empresa-demo get pods
kubectl -n empresa-demo get services
kubectl -n empresa-demo get ingress
```

Comprobar también los recursos utilizados:

```bash
kubectl -n empresa-demo top pods
```

Si algún pod no inicia, consultar su descripción:

```bash
kubectl -n empresa-demo describe pod <nombre-del-pod>
```

El despliegue se considera listo para pruebas funcionales cuando los servicios necesarios están disponibles y responden correctamente.

## 6. Consultar logs

Para revisar los logs de un pod:

```bash
kubectl -n empresa-demo logs <nombre-del-pod>
```

Para seguir los logs mientras el servicio funciona:

```bash
kubectl -n empresa-demo logs -f <nombre-del-pod>
```

Si el pod tiene varios contenedores, se debe indicar el contenedor correspondiente con la opción `-c`.

Antes de reportar un error conviene registrar el servicio afectado, la fecha, el mensaje encontrado y los pasos que lo provocaron.

No incluir contraseñas ni tokens en las evidencias.

## 7. Revertir un despliegue

Si una actualización provoca problemas, primero revisar el historial:

```bash
helm history empresa-demo -n empresa-demo
```

Para regresar a una revisión anterior:

```bash
helm rollback empresa-demo <revision> -n empresa-demo
```

Después comprobar nuevamente los pods:

```bash
kubectl -n empresa-demo get pods
```

La revisión debe elegirse a partir del historial real de Helm.

Un rollback de Helm no garantiza revertir cambios de base de datos. Si hubo migraciones, se debe revisar el procedimiento de recuperación antes de ejecutarlo.

## 8. Encendido y apagado de testing

Plataforma cuenta con comandos para controlar la máquina virtual y reducir costos.

Desde la raíz del repositorio:

Para apagar:

```bash
make testing-down
```

Para encender:

```bash
make testing-up
```

Estos comandos requieren permisos sobre la máquina virtual de Google Cloud.

Después de encender, se debe restablecer el túnel IAP y comprobar que el nodo y los servicios estén disponibles.

No apagar testing mientras otro equipo esté realizando pruebas sin avisarle primero.

## 9. Problemas frecuentes

### No hay conexión con Kubernetes

Verificar que la máquina virtual esté encendida, que el túnel IAP siga activo y que KUBECONFIG apunte al archivo correcto.

### Los pods no inician

Consultar `kubectl describe pod` y los logs. Revisar errores de imágenes, configuración, secretos y recursos disponibles.

### La imagen no se descarga

Confirmar que la etiqueta exista en GHCR y que el clúster tenga permisos para descargarla.

### El servicio no responde

Comprobar el estado de los pods, el Service, el Ingress y los logs de la aplicación.

### Una actualización falla

Revisar el historial con `helm history` y coordinar un rollback si es necesario.

## 10. Registro de pruebas

Cada prueba de despliegue debe registrar:

- Fecha de ejecución.
- Persona que realizó la prueba.
- Namespace utilizado.
- SHA de la imagen desplegada.
- Comandos ejecutados.
- Resultado obtenido.
- Problemas encontrados y solución aplicada.

La evidencia puede incluir resultados de terminal, capturas o enlaces a los registros correspondientes.

## 11. Validación del runbook

Antes de considerar completa esta guía, una persona de otro equipo deberá seguirla en el entorno autorizado.

Se debe comprobar que puede acceder al clúster y realizar o verificar un despliegue o rollback, según sus permisos.

El resultado se registrará en el Issue #101.

## Referencias

- `platform/deploy/README.md`
- `platform/deploy/cluster/README.md`
- `platform/deploy/helm/stack/README.md`
- `docs/runbooks/jenkins.md`

Este documento reúne los procedimientos existentes. Su ejecución completa en el entorno real de testing queda sujeta a la disponibilidad del clúster y los permisos correspondientes.

## 12. Despliegue completo desde cero

1. Clúster (una vez): scripts 00 a 20 de `platform/deploy/cluster/`.
2. Cuenta de despliegue (una vez): `NS=empresa-demo ./32-make-deployer-kubeconfig.sh`; sube el archivo a Jenkins (`kubeconfig-deployer`).
3. Imágenes: `GHCR_USER=... GHCR_TOKEN=... make testing-images` (el token necesita write:packages).
4. Despliegue: job `deploy-testing` de Jenkins con `IMAGE_TAG=<sha>`; o a mano, con el túnel IAP abierto:
   `make testing-deploy TESTING_IP=<ip> IMAGE_TAG=<sha> GHCR_USER=... GHCR_TOKEN=...`
5. Reinicio desde cero: `make testing-reset` y repetir el paso 4.

URLs (http://empresa-demo.<IP>.sslip.io): /api/access/v1/login, /api/access/v1/.well-known/jwks.json,
/api/events/v1/events, /api/incidents/v1/incidents/, /api/problems/v1/problemas/, /api/knowledge/v1/soluciones/?q=...
Administrador de ejemplo: admin@demo.help-chair.test (la contraseña está en el Secret `demo-admin`).

## 13. HTTPS y nombres de subdominio

El ambiente de testing responde por HTTPS en `https://empresa-demo.testing.help-chair.duckdns.org`
(Service Desk y API) y en `https://testing.help-chair.duckdns.org` (sitio público).

### Cómo está armado
- **DNS:** DuckDNS apunta `help-chair.duckdns.org` y todos sus subdominios a la IP estática de la VM
  (wildcard de varios niveles, comprobado con `dig`).
- **Ingress:** Traefik de k3s (ingress-nginx está retirado; ver D-29), con redirección HTTP→HTTPS
  y `allowExternalNameServices` para llegar al frontend global (`manifests/traefik-config.yaml`).
- **Certificados:** cert-manager con tres emisores: `hc-selfsigned` (CA propia), `letsencrypt-staging`
  y `letsencrypt-prod` (HTTP-01 por host; no hay certificado wildcard, ver D-30).
  Cada empresa nueva pide el suyo en su primer acceso y tarda de 30 a 60 s.

### Configuración (`platform/deploy/cluster/testing.env`, no versionado)
| Variable | Valor |
|---|---|
| `TESTING_IP` | IP estática de la VM |
| `BASE_DOMAIN` | `testing.help-chair.duckdns.org` (vacío = `<IP>.sslip.io`) |
| `TLS_MODE` | `selfsigned`, `letsencrypt-staging` o `letsencrypt-prod` |
| `ACME_EMAIL` | contacto de Let's Encrypt |
| `CERT_MANAGER_VERSION` | versión del chart de cert-manager |

### Procedimiento desde cero (administrador, túnel IAP abierto)
1. VM y clúster: scripts `00` a `20` (sección 4 del README del clúster).
2. `make testing-tls`: instala cert-manager y configura Traefik y los emisores.
3. DNS: `DUCKDNS_TOKEN=… make testing-dns`; comprueba `dig +short probe.testing.<dominio>`.
4. Cuenta de despliegue: `NS=empresa-demo ./32-make-deployer-kubeconfig.sh`.
5. Imágenes: `make testing-images` (seis servicios y frontend, mismo SHA).
6. Despliegue: `make testing-deploy` (o el job `deploy-testing` de Jenkins).
7. Comprobación: `NS=empresa-demo make testing-verify`.

### Pasar de autofirmado a Let's Encrypt
Empieza con `letsencrypt-staging` y comprueba que emite; después `letsencrypt-prod`.
Cambia `TLS_MODE`, ejecuta `scripts/22-configure-ingress-tls.sh` y `make testing-deploy`.
Si el emisor no cambia, borra el Secret (`kubectl -n <ns> delete secret <host>-tls`).

### Certificado autofirmado
Exporta la CA y valida la cadena:
```bash
kubectl -n cert-manager get secret hc-testing-ca -o jsonpath='{.data.tls\.crt}' | base64 -d > hc-testing-ca.crt
TLS_MODE=selfsigned CA_FILE=hc-testing-ca.crt make testing-verify
```
Con staging o autofirmado, los navegadores y `curl` avisarán: solo producción es de confianza.

### Problemas frecuentes
| Síntoma | Qué hacer |
|---|---|
| `Certificate` en `False` | `kubectl describe certificate,challenge -A`; suele ser DNS o el puerto 80 |
| `challenge` en `pending` | Espera 1 o 2 minutos; el pod `cm-acme-http-solver` debe estar `Running` |
| HTTP no redirige | Revisa `kubectl -n kube-system get helmchartconfig traefik` y la versión del chart |
| Error de límite de emisión | Usa `letsencrypt-staging` y espera; son límites de Let's Encrypt |
| El frontend de otra empresa abre el sitio público | `BASE_DOMAIN` del frontend no coincide con el del stack |
