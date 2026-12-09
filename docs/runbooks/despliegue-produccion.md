# Runbook: despliegue a producción con aprobación manual

Cómo sale una versión de Help Chair a producción: se dispara con una etiqueta, alguien autorizado la aprueba en Jenkins, se despliega con Helm, se verifica y, si falla, se revierte sola. Relacionado con el issue #360.

**Práctica ITIL v4:** Release Management / Deployment Management.

## Resumen del flujo

1. **Etiqueta.** El responsable de la versión crea `vMAYOR.MENOR.PARCHE` sobre un commit **ya probado en testing** y la sube a GitHub.
2. **Imágenes.** El workflow *Publicar imágenes* detecta la etiqueta. Si las imágenes de ese SHA ya existen en GHCR, las **reutiliza** y les agrega la etiqueta de versión: así llega a producción exactamente lo que se probó. Si no existen, las construye con las dos etiquetas.
3. **Validación.** El job **`hc-deploy-production`** de Jenkins descubre la etiqueta (revisa cada 2 minutos). Valida el formato, ejecuta `make helm-check` y `make production-check` e imprime el **plan** con los comandos exactos. Después espera hasta 30 minutos a que las 7 imágenes existan con el SHA y la versión, y confirma que **las dos etiquetas apuntan al mismo digest**.
4. **Aprobación.** El build se detiene en *“¿Desplegar vX.Y.Z en producción?”*. Solo los usuarios de `PRODUCTION_APPROVERS` (y `admin`) pueden aprobar. Jenkins registra quién lo hizo. Si nadie responde en 24 h, el build se cancela sin tocar nada. Mientras espera no ocupa un executor.
5. **Despliegue.** `platform/deploy/release/production.py deploy`:
   - comprueba que cada release exista y esté en `deployed`; si alguno no lo está, **no toca nada**;
   - ejecuta `helm upgrade --install … --reset-then-reuse-values`, primero sobre el frontend global y luego sobre cada empresa de `PRODUCTION_TENANTS`. Conserva los valores propios de cada empresa (host, tenantId, Secrets externos) y solo cambia la imagen (por SHA) y el perfil `values-production.yaml`;
   - escribe en la descripción del release: `vX.Y.Z sha=<12> aprobado por <usuario> build <URL>`.
6. **Smoke tests.** Ejecuta `smoke-ready.sh` en cada empresa (`/health/ready` de los 6 servicios) y, si están configuradas, comprueba las URLs públicas de `PRODUCTION_URLS`.
7. **Rollback automático.** Si falla cualquier `helm upgrade`, smoke test o URL, hace `helm rollback` a la revisión anterior de **todo lo que se actualizó**, en orden inverso, y repite el smoke test. El build termina en rojo.
8. **Evidencia.** El log muestra `helm history` de cada release. Además se archiva el reporte `.release-reports/production-vX.Y.Z.json` y la descripción del build dice qué versión se aprobó y quién la aprobó.

Las empresas nuevas **no** se instalan por aquí: este pipeline solo actualiza releases que ya existen. Una empresa se da de alta con `make tenant-create` (ver `alta-empresa.md`).

## Responsables

| Rol | Quién | Qué hace |
|---|---|---|
| Responsable de la versión | Quien prepara el release (issue #374) | Elige el commit probado, crea la etiqueta y revisa el plan del build |
| Aprobador | Usuarios de Jenkins en `PRODUCTION_APPROVERS` (por omisión `admin`, de Plataforma) | Revisa el plan y aprueba o cancela |
| Plataforma | Usuario `admin` de Jenkins | Credenciales, permisos y rollback manual si el automático falla |

Regla de **cuatro ojos**: siempre que se pueda, quien aprueba no es quien creó la etiqueta. El aprobador debe existir como usuario en `casc.yaml`. Todos los usuarios tienen `Overall/Read`, así que pueden ver el build y aprobarlo si están en la lista.

## Preparación (una vez, Plataforma)

1. **Releases existentes.** El frontend global (`frontend` en el namespace `frontend`) y cada empresa (`<empresa>-production`, instalada con `make tenant-create` y `AMBIENTE=production`), con su Secret `ghcr-pull`.
2. **Cuenta de despliegue** con permisos mínimos. Hoy producción comparte el clúster k3s de la VM `hc-testing` (ver `platform/deploy/README.md`, “Ambientes”), así que se usa el kubeconfig de administrador de `11-fetch-admin-kubeconfig.sh` con el túnel IAP abierto:

   ```bash
   cd platform/deploy/cluster/scripts
   KUBECONFIG=kubeconfig-admin.yaml \
     TENANTS="empresa-a-production empresa-b-production" ./33-make-production-deployer-kubeconfig.sh
   base64 -w0 kubeconfig-production.yaml   # valor de KUBECONFIG_PRODUCTION_B64
   ```

   Al agregar una empresa, repite el script con la lista **completa**. El token caduca a los 30 días (`DURATION`): renuévalo con el mismo comando.
3. **Variables en el `.env` de Jenkins** (ver `platform/deploy/jenkins/.env.example`):

   | Variable | Ejemplo | Para qué |
   |---|---|---|
   | `KUBECONFIG_PRODUCTION_B64` | salida del paso 2 | Credencial `kubeconfig-production` |
   | `PRODUCTION_TENANTS` | `empresa-a-production,empresa-b-production` | Empresas que actualiza cada versión |
   | `PRODUCTION_APPROVERS` | `admin,team-incidents` | Quién puede aprobar |
   | `PRODUCTION_URLS` | `https://<dominio>/` | URLs públicas que deben responder (opcional). El dominio real no se escribe en el repo |
   | `PRODUCTION_IAP_VM` / `PRODUCTION_ZONE` | `hc-testing` / `us-central1-a` | VM a la que se abre el túnel IAP (hoy la misma que testing). Reutiliza `GCP_DEPLOYER_KEY_B64` y `GCP_PROJECT_ID`, que ya usa `deploy-testing` |

4. **Recargar Jenkins**: `docker compose -f platform/deploy/local/compose.yaml --profile ci up -d --build jenkins` (o `podman compose`; ver `jenkins.md`). Aparece el job `hc-deploy-production`.
5. **Comprobar los permisos** con el kubeconfig generado:

   ```bash
   export KUBECONFIG=kubeconfig-production.yaml
   kubectl auth can-i patch deployments -n empresa-a-production   # yes
   kubectl auth can-i create namespaces                           # no
   kubectl auth can-i get secrets -n kube-system                  # no
   ```

## Publicar una versión

1. Confirma que el commit ya está desplegado en testing y que pasó los smoke tests y los E2E (`deploy-testing.md`).
2. Revisa el plan sin tocar el clúster:

   ```bash
   make production-plan VERSION=v1.0.0 IMAGE_TAG=<sha-completo> TENANTS=empresa-a-production
   ```

3. Crea y sube la etiqueta anotada:

   ```bash
   git fetch origin --tags
   git tag -a v1.0.0 <sha-completo> -m "Help Chair v1.0.0"
   git push origin v1.0.0
   ```

4. Espera a que *Publicar imágenes* termine en GitHub Actions. En unos minutos aparece el build `v1.0.0` dentro de `hc-deploy-production`.

Las etiquetas con más de 3 días no se construyen solas, para que el primer escaneo no despliegue versiones viejas. Para repetir una, `admin` la lanza a mano y pasa otra vez por la aprobación.

## Aprobar

En Jenkins: `hc-deploy-production` → `v1.0.0` → **Aprobar y desplegar** o **Abort**. Antes de aprobar:

- [ ] El log de *Validar etiqueta e imágenes* muestra el plan con las empresas y el SHA esperados.
- [ ] Las imágenes quedaron en OK (versión = SHA, mismo digest).
- [ ] Hay notas de la versión y los equipos saben de la ventana de despliegue.
- [ ] Ningún equipo avisó de migraciones irreversibles (ver “Migraciones”).

## Qué versión corre y quién la aprobó

```bash
helm history empresa-a-production -n empresa-a-production --max 5
```

```
REVISION  UPDATED   STATUS      CHART           APP VERSION  DESCRIPTION
7         …         superseded  hc-stack-1.0.0  1.0.0        Install complete
8         …         deployed    hc-stack-1.0.0  1.0.0        v1.0.0 sha=0695514e2ddd aprobado por admin build https://…/deploy-production/job/v1.0.0/1/
```

Los mismos datos están en la descripción del build de Jenkins y en el reporte archivado `.release-reports/production-v1.0.0.json`.

## Si algo falla

| Resultado del build | Qué pasó | Qué hacer |
|---|---|---|
| Rojo antes de la aprobación | Etiqueta inválida, chart roto o imágenes incompletas | Corregir y crear una etiqueta nueva (`v1.0.1`). No se tocó producción |
| Rojo, código 2 | Un release no existe o no está en `deployed` | No se tocó nada. Resolver con `rollback.md` y relanzar |
| Rojo, código 1, “revertido” | Falló un upgrade, smoke test o URL; todo volvió a su revisión anterior | Revisar el log y avisar al equipo del servicio que falló |
| Rojo, código 3, “rollback fallido” | El rollback también falló | **Urgente**: seguir `rollback.md` a mano con el reporte (trae la revisión de origen de cada release) |

### Migraciones

Un rollback de Helm **no revierte la base de datos**. Si la versión aplicó migraciones, la anterior puede encontrarse con un esquema más nuevo. Por eso la etapa "Validar etiqueta e imágenes" corre `make migrations-check` contra la etiqueta anterior y detiene el build si una migración nueva rompe a la versión anterior sin estar justificada. Los equipos deben avisar antes de aprobar si su versión trae una migración justificada como destructiva (política en [`migraciones-compatibles.md`](migraciones-compatibles.md)).

## Permisos mínimos

| Pieza | Permiso |
|---|---|
| Job `hc-deploy-production` | Solo `admin` puede lanzarlo o cancelarlo (ningún rol de equipo coincide); los equipos lo ven |
| Aprobación | Solo `PRODUCTION_APPROVERS` y `admin` |
| Cuenta `hc-release/jenkins-production` | Rol `admin` **solo** en cada `<empresa>-production` y en `frontend`, más `ResourceQuota`/`LimitRange` en los de empresa (el chart los gestiona). No crea namespaces ni toca recursos del clúster ni otros namespaces. Token de 30 días |
| GHCR | Solo lectura de manifiestos para comprobar las imágenes. Hoy usa la credencial `ghcr-push`; se recomienda un token solo con `read:packages` |
| Imágenes en el clúster | Secret `ghcr-pull` de cada namespace (lo crea el alta de empresa) |

## Plan B: Jenkins no disponible

Solo con una aprobación registrada en el issue de la versión (quién, cuándo y qué versión). Desde una máquina con el túnel o acceso a la API:

```bash
export KUBECONFIG=kubeconfig-production.yaml
python3 platform/deploy/release/production.py deploy --version v1.0.0 --image-tag <sha-completo> \
  --approver <usuario-que-aprobó> --tenants empresa-a-production
```

Hace exactamente lo mismo que Jenkins, incluido el rollback, y deja el reporte en `.release-reports/`.

## Validación de este runbook

Comprobado el 08/12/2026, sin clúster de producción:

- `make production-check`: 14 pruebas del orden, el rechazo previo, el rollback (por upgrade, smoke y URL), el rollback fallido y la verificación de imágenes en GHCR.
- `production.py plan` con datos reales de `develop`.
- Helm 4.3.3: existen `--reset-then-reuse-values`, `--wait-for-jobs` y `--description`; el chart renderiza en producción con los valores de una empresa de `tenant_create.py` y conserva su host. La imagen de Jenkins trae Helm 3.16.4, que también tiene esas opciones (`--reset-then-reuse-values` existe desde Helm 3.14).
- `33-make-production-deployer-kubeconfig.sh` con `DRY_RUN=1`.

**Pendiente:** no se ha ejecutado contra el clúster ni en un Jenkins real. Falta:

1. preparar la cuenta y las variables (sección “Preparación”);
2. publicar una etiqueta de prueba (por ejemplo `v0.9.0`) sobre un commit ya probado en testing;
3. aprobarla, provocar una vez un smoke test fallido para ver el rollback;
4. registrar en el issue #360 el `helm history` y la descripción del build.

El ensayo completo con forma de producción corresponde a #357.
