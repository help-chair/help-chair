# platform/deploy

[English below ↓](#english)

> Infraestructura de despliegue de Help Chair: entorno local, clúster k3s con los ambientes de testing y producción, charts de Helm, CI/CD en Jenkins y entrega de accesos. / Help Chair deployment infrastructure: local environment, k3s cluster hosting testing and production, Helm charts, Jenkins CI/CD and access handover.

| | |
|---|---|
| **Equipo / Team** | Plataforma / Platform (Equipo 7) |
| **Práctica ITIL v4 / ITIL v4 practice** | Deployment Management / Infrastructure and Platform Management / Release Management |
| **Versión / Version** | `v1.0.0` (etiqueta / tag `platform-deploy/v1.0.0`) · chart `hc-stack` 1.0.0 |
| **Contratos / Contracts** | `contracts/` |

## Español

### Responsabilidad

**Hace:**
- **Entorno local** (`local/`): el compose que levanta el stack completo en la máquina de cada integrante, el plan B con `podman kube play` y el servicio de Jenkins (perfil `ci`).
- **Clúster** (`cluster/`): k3s en una VM de Google Cloud con Traefik, cert-manager y metrics-server; cuentas de solo lectura; apagado, encendido y horario automático; y las herramientas para dar de alta, suspender y reactivar empresas.
- **Charts de Helm** (`helm/`):
  - `hc-stack`: el stack de una empresa. Incluye un servicio Django con su PostgreSQL por cada archivo de `services/`, el broker NATS, Mailpit o SMTP, ingress, aislamiento de red, cuotas, respaldos y la página de suspensión.
  - `hc-frontend`: el frontend global (sitio público y Service Desk).
- **CI/CD** (`Jenkinsfile*`, `jenkins/`, `release/`): Jenkins configurado como código, el CI de esta carpeta, el despliegue a testing, el despliegue a producción con aprobación manual, el alta de empresas y los escaneos de seguridad.
- **Secretos, seguridad y recursos** (`secrets/`, `security/`, `resources/`): Secrets externos por empresa y ambiente; escaneos con pip-audit, npm audit, Trivy y ZAP; presupuesto y medición de recursos.

**No hace:** no contiene el código de los servicios, ni el del gateway (`platform/gateway/`), ni el del frontend. Cada equipo aporta solo `helm/stack/services/<su-servicio>.yaml`.

### Ambientes

| Ambiente | Dónde corre | URLs | Herramientas para desplegar |
|---|---|---|---|
| **Local** | La máquina de cada integrante | `http://localhost:<puerto>` (ver [`local/README.md`](local/README.md)) | `make up`; plan B con `make kube-build kube-up` |
| **Testing** | Clúster k3s de la VM `hc-testing` (Google Cloud) | `https://testing.<dominio>` y `https://<empresa>.testing.<dominio>`. **Hoy sin DNS:** esos nombres no resuelven | `make testing-deploy` o el job `deploy-testing`, con `BASE_DOMAIN=testing.<dominio>` (en el entorno o en `cluster/testing.env`) |
| **Producción** | El mismo clúster k3s | `https://<dominio>` (sitio público) y `https://<empresa>.<dominio>` (Service Desk y API de cada empresa). Certificados de Let's Encrypt | Empresa de ejemplo: `make testing-deploy` o el job `deploy-testing`, con `BASE_DOMAIN=<dominio>`. Empresas nuevas: `Jenkinsfile.provision` o `make tenant-create` con `AMBIENTE=production`. Versiones nuevas: etiqueta `vX.Y.Z` → job `deploy-production` con aprobación manual ([runbook](../../docs/runbooks/despliegue-produccion.md)) |

- `<dominio>` es el dominio de DuckDNS del proyecto. No se escribe en el repositorio: se entrega por el canal privado junto con las credenciales (ver [Entrega de URLs, credenciales y accesos](#entrega-de-urls-credenciales-y-accesos)).
- Los dos ambientes de la nube comparten la VM, el ingress y cert-manager. Los separan el dominio y el namespace de cada instalación: `<empresa>-testing` y `<empresa>-production` (ver [`cluster/README-isolation.md`](cluster/README-isolation.md)). La empresa de ejemplo usa el namespace `empresa-demo`.
- Los nombres `hc-testing`, `hc-testing-ip` y los objetivos `make testing-*` vienen de cuando el clúster solo alojaba testing; hoy aplican a los dos ambientes.
- **La VM tiene horario automático** (lunes a viernes, de 08:00 a 22:00, `America/Mexico_City`). Fuera de ese horario no responde **ningún** ambiente de la nube: enciéndela con `make testing-up` (sección [Apagado, encendido y horario](#apagado-encendido-y-horario-automático-hc-testing)).

### Diagrama de despliegue

```mermaid
flowchart LR
    devs["Equipos"] -->|"push y PR"| gh["GitHub<br/>help-chair/help-chair"]
    gh -->|"escaneo de ramas"| ci

    subgraph jenkins["Jenkins (contenedor, perfil ci del compose)"]
        ci["Job multibranch por servicio<br/>lint · test · build · push"]
        deploy["deploy-testing<br/>Jenkinsfile.deploy"]
        production["deploy-production<br/>Jenkinsfile.production<br/>etiqueta vX.Y.Z + aprobación"]
        provision["Alta de empresa<br/>Jenkinsfile.provision"]
        security["security<br/>Jenkinsfile.security"]
    end

    ci -->|"imagen :SHA"| ghcr[("GHCR<br/>ghcr.io/help-chair/hc-*")]
    deploy -->|"helm upgrade --install"| iap
    production -->|"helm upgrade --install<br/>smoke y rollback"| iap
    provision -->|"helm upgrade --install"| iap
    plat["Plataforma<br/>kubeconfig de administrador"] --> iap
    ro["Equipos y entrega<br/>kubeconfig de solo lectura"] --> iap
    iap["Túnel IAP de Google"] --> k8sapi

    users["Usuarios"] -->|"HTTPS"| dns["DuckDNS<br/>dominio del proyecto<br/>y subdominios"]
    dns --> traefik

    subgraph gcp["Google Cloud · VM hc-testing · k3s"]
        k8sapi["API de Kubernetes :6443"]
        traefik["Traefik (ingress)<br/>certificados de cert-manager"]
        subgraph nsfront["namespace frontend"]
            front["hc-frontend<br/>sitio público y Service Desk"]
        end
        subgraph nsstack["namespace por empresa: empresa-demo, empresa-ambiente"]
            apis["6 servicios Django<br/>access · events · requests<br/>incidents · problems · knowledge"]
            workers["Workers, Jobs y CronJobs<br/>siembra y respaldos (si backups.enabled)"]
            dbs[("PostgreSQL por servicio<br/>TimescaleDB en events")]
            nats["NATS JetStream"]
            mail["Mailpit en testing<br/>SMTP en producción"]
        end
    end

    traefik -->|"/"| front
    traefik -->|"/api/servicio/v1"| apis
    ghcr -->|"pull con ghcr-pull"| apis
    apis --> dbs
    apis --> nats
    workers --> dbs
    workers --> nats
    apis --> mail
```

1. Los equipos suben su código a GitHub. Jenkins corre el `Jenkinsfile` de cada servicio y publica la imagen `ghcr.io/help-chair/hc-<servicio>:<SHA>`.
2. Plataforma despliega con el job `deploy-testing` (empresa de ejemplo) o con el alta de empresa (`Jenkinsfile.provision`). Helm instala el chart en el namespace de la empresa a través del túnel IAP. Las versiones de producción salen con una etiqueta `vX.Y.Z`: el job `deploy-production` espera la aprobación de un responsable, actualiza las empresas, corre los smoke tests y revierte si fallan.
3. DuckDNS resuelve `<dominio>` y sus subdominios a la IP estática de la VM. Traefik sirve HTTPS con los certificados de cert-manager y enruta `/` al frontend y `/api/<servicio>/v1` a cada servicio.
4. La API de Kubernetes no se expone a internet: solo se entra por el túnel IAP, con el kubeconfig de administrador (Plataforma) o con uno de solo lectura (equipos y entrega).

### Mapa de la carpeta

| Ruta | Para qué | Empieza por |
|---|---|---|
| `local/` | Compose local, plan B (`kube/`), modo de observaciones con mTLS y Jenkins (perfil `ci`) | [`local/README.md`](local/README.md) |
| `cluster/` | Crear y operar el clúster: scripts numerados y manifiestos de TLS e ingress | [`cluster/README.md`](cluster/README.md) |
| `cluster/` (empresas) | Alta manual (`tenant_create.py`), alta automática (`tenant_provision.py`), administrador inicial, suspensión y aislamiento | [`README-provisioning.md`](cluster/README-provisioning.md), [`README-admin.md`](cluster/README-admin.md), [`README-isolation.md`](cluster/README-isolation.md), [`e2e-tenant-provisioning.md`](cluster/e2e-tenant-provisioning.md) |
| `helm/stack/` | Chart `hc-stack` y sus perfiles `values-dev.yaml`, `values-testing.yaml` y `values-production.yaml` | [`helm/stack/README.md`](helm/stack/README.md) |
| `helm/frontend/` | Chart `hc-frontend` del frontend global | `cluster/scripts/60-deploy-testing.sh` |
| `helm/` (validación) | `check.sh`, `check_values.py`, `check_events.py` y referencias de imagen en testing | [`helm/README-testing-images.md`](helm/README-testing-images.md) |
| `jenkins/` | Imagen de Jenkins, plugins y `casc.yaml` (usuarios, roles, credenciales y jobs) | [`docs/runbooks/jenkins.md`](../../docs/runbooks/jenkins.md) |
| `Jenkinsfile` | CI de esta carpeta | [CI/CD en Jenkins](#cicd-en-jenkins) |
| `Jenkinsfile.deploy` | Despliegue de la empresa de ejemplo | [CI/CD en Jenkins](#cicd-en-jenkins) |
| `Jenkinsfile.production`, `release/` | Despliegue a producción: etiqueta, aprobación, `helm upgrade`, smoke y rollback (`release/production.py`) | [`docs/runbooks/despliegue-produccion.md`](../../docs/runbooks/despliegue-produccion.md) |
| `Jenkinsfile.provision` | Alta de una empresa | [`cluster/README-provisioning.md`](cluster/README-provisioning.md) |
| `Jenkinsfile.security` | Escaneos de seguridad | [`security/README.md`](security/README.md) |
| `broker/` | Configuración de NATS y modo seguro (mTLS) | [`broker/README.md`](broker/README.md) |
| `secrets/` | Secrets externos por empresa y ambiente (`manage.py`) | [`secrets/README.md`](secrets/README.md) |
| `security/` | `scan.sh` y excepciones de Trivy (`.trivyignore`) | [`security/README.md`](security/README.md) |
| `resources/` | Presupuesto y medición de recursos | [`README-budget.md`](resources/README-budget.md), [`README-collector.md`](resources/README-collector.md) |
| `k8s/testing-resources.yaml` | Cuota y LimitRange del testing anterior al chart (los namespaces de empresa reciben la suya por Helm) | [`resources/testing-budget.md`](resources/testing-budget.md) |
| `GHCR-POLICY.md` | Política de etiquetas y almacenamiento de imágenes | [`GHCR-POLICY.md`](GHCR-POLICY.md) |
| `smoke-ready.sh`, `test-smoke-local.sh` | Smoke del despliegue: `/health/ready` de cada servicio de un namespace | `SMOKE_NAMESPACE=<ns> bash platform/deploy/smoke-ready.sh` |
| `.env.example` | Variables genéricas de la plantilla inicial del monorepo; ningún script lo lee | — |

### Comandos desde la raíz del repositorio

| Grupo | Comandos | Qué hacen |
|---|---|---|
| Entorno local | `make up` · `down` · `logs` · `reset` · `health` · `demo-seed` | Levanta, detiene, revisa y siembra el stack local |
| Plan B local | `make kube-build` · `kube-up` · `kube-down` · `kube-reset` | El mismo stack con `podman kube play` |
| Validación | `make compose-check` · `helm-check` · `deploy-check` | Compose y manifiestos; `helm lint` y `helm template` por ambiente (con kubeconform); las dos, igual que Jenkins |
| VM y clúster | `make testing-up` · `testing-down` · `testing-schedule` · `testing-tls` · `testing-dns` · `testing-verify` | Enciende y apaga la VM, programa el horario, instala TLS, apunta DuckDNS y comprueba HTTPS |
| Despliegue | `make testing-images` · `testing-deploy` · `testing-rollback` · `testing-reset` | Publica imágenes, despliega y siembra la empresa de ejemplo, revierte o borra su namespace |
| Producción | `make production-plan` · `production-check` | Muestra el plan de un despliegue sin tocar el clúster; pruebas de `release/production.py` |
| Empresas | `make tenant-create` · `tenant-provision` · `tenant-admin-initialize` · `tenant-suspend` · `tenant-resume` · `tenant-status` | Alta manual o automática, invitación del administrador, suspensión y reactivación |
| Pruebas sin clúster | `make tenant-create-check` · `tenant-provision-check` · `tenant-admin-check` · `tenant-suspend-check` | Regresiones críticas de las herramientas de empresas |
| Aislamiento y recursos | `make test-isolation KUBE_CONTEXT=...` · `resource-check` | Prueba real de aislamiento y cuotas; inventario y cuotas de testing y producción |
| Seguridad | `make security-deps` · `security-images` · `security-zap` | pip-audit y npm audit; Trivy sobre las imágenes; ZAP baseline |

`make help` lista todos los objetivos con su descripción.

### CI/CD en Jenkins

Jenkins corre como contenedor (servicio `jenkins`, perfil `ci` de `local/compose.yaml`) y toda su configuración es código en `jenkins/` (ver [`docs/runbooks/jenkins.md`](../../docs/runbooks/jenkins.md)). Las contraseñas y los tokens salen de `jenkins/.env`, que nunca se sube.

| Job | Archivo | Cuándo corre | Qué hace |
|---|---|---|---|
| Multibranch por servicio (7) | `services/<servicio>/Jenkinsfile`, `frontend/Jenkinsfile` | Cada rama y PR | Lint, pruebas, build y publicación de la imagen en GHCR |
| CI de `platform/deploy` | `platform/deploy/Jenkinsfile` | Cambios en `platform/deploy/**` o en el `Makefile` de la raíz | Herramientas → controlador de aprovisionamiento → scripts del clúster (ShellCheck) → compose y plan B → Helm (incluye `make production-check`) |
| `deploy-testing` | `Jenkinsfile.deploy` | A mano (Plataforma) | Comprueba las imágenes en GHCR, abre el túnel IAP, despliega la empresa de ejemplo, corre el smoke y el E2E |
| `deploy-production` | `Jenkinsfile.production` | Cada etiqueta `vX.Y.Z` nueva (solo descubre etiquetas) | Valida, espera las imágenes de la versión, **pide aprobación** (`PRODUCTION_APPROVERS`), actualiza las empresas, corre los smoke tests y revierte si fallan ([runbook](../../docs/runbooks/despliegue-produccion.md)) |
| Alta de empresa | `Jenkinsfile.provision` | A mano, con la solicitud verificada | Aprovisiona `<empresa>-<ambiente>` (ver [`cluster/README-provisioning.md`](cluster/README-provisioning.md)) |
| `security` | `Jenkinsfile.security` | A mano y cada lunes a las 6 (`H 6 * * 1`, hora del servidor de Jenkins) | pip-audit, npm audit, Trivy y ZAP baseline |

El job multibranch del CI de esta carpeta sigue la lógica de `platform/templates/Jenkinsfile.template` (checkout explícito, filtro por carpeta, primer build y `FORCE_CI`; ver `platform/templates/README-jenkins.md`):

| Configuración del job multibranch | Valor |
|---|---|
| Origen | `help-chair/help-chair` (el mismo del resto de los jobs) |
| Script Path | `platform/deploy/Jenkinsfile` |
| Parámetro | `FORCE_CI` (por defecto `false`) |

**Herramientas que debe tener el agente** (además de Git, Make, `uv` y Python 3.12 de la plantilla): `helm`, `kubeconform` y `shellcheck`. La imagen de `jenkins/Dockerfile` fija **Helm 3.16.4** y `kubectl` 1.35.0; el alta de empresas está validada con Helm 3 (ver [`cluster/e2e-tenant-provisioning.md`](cluster/e2e-tenant-provisioning.md)). En CI **no se omite ninguna validación**: con `REQUIRE_KUBECONFORM=true`, si falta `kubeconform` el build falla.

Validar la sintaxis de un Jenkinsfile con el linter de Jenkins (token API de Jenkins, igual que en la guía de la plantilla):

```bash
read -r -p 'URL de Jenkins: ' JENKINS_URL
read -r -p 'Usuario de Jenkins: ' JENKINS_USER
curl --fail-with-body --user "$JENKINS_USER" \
  --form 'jenkinsfile=<platform/deploy/Jenkinsfile' \
  "${JENKINS_URL%/}/pipeline-model-converter/validate"
```

Debe responder `Jenkinsfile successfully validated.`.

### Versiones y releases

- Esta carpeta se versiona con SemVer, con etiquetas `platform-deploy/vX.Y.Z` sobre `main` ([`CONTRIBUTING.md`](../../CONTRIBUTING.md), sección 6). No publica ninguna imagen propia.
- **Versión actual:** `v1.0.0`. El chart `hc-stack` está en 1.0.0 (`helm/stack/Chart.yaml`); `hc-frontend` sigue en 0.1.0.
- **Imágenes:** se despliegan por el SHA del commit (`global.imageTag`) y nunca con `latest` ([`GHCR-POLICY.md`](GHCR-POLICY.md)). Para volver a una imagen anterior: [`docs/runbooks/rollback.md`](../../docs/runbooks/rollback.md).

**Cómo publicar una versión:**

1. Si cambió `helm/stack/`, sube `version` y `appVersion` en `helm/stack/Chart.yaml` y valida con `make helm-check`.
2. Fusiona `develop` → `main` con un merge commit.
3. Crea la etiqueta anotada sobre `main` y súbela:
   ```bash
   git switch main && git pull
   git tag -a platform-deploy/v1.0.0 -m "platform-deploy v1.0.0"
   git push origin platform-deploy/v1.0.0
   ```
4. Empaqueta el chart (la carpeta `dist/` está en `.gitignore`):
   ```bash
   helm package platform/deploy/helm/stack -d dist/
   ```
5. Crea el GitHub Release de la etiqueta con las notas de la versión y adjunta `dist/hc-stack-<versión>.tgz`.

### Entrega de URLs, credenciales y accesos

- **Nada de esto va al repositorio:** ni contraseñas, ni tokens, ni kubeconfig, ni `jenkins/.env`. `.gitignore` ya excluye `kubeconfig-*.yaml` y `.env`.
- Las URLs y las credenciales se entregan **por un canal privado** acordado con quien recibe (por ejemplo, un gestor de contraseñas compartido o un mensaje cifrado). Nunca en issues, PR, commits ni chats del equipo.
- Cada acceso debe caducar o revocarse al terminar la entrega.

| Acceso | Para qué | Cómo lo crea Plataforma | Cómo se revoca |
|---|---|---|---|
| URLs de los ambientes | Usar el sistema | Tabla de [Ambientes](#ambientes) | — |
| Administrador de la empresa de ejemplo | Entrar al Service Desk como administrador | Usuario `admin@demo.help-chair.test`. Contraseña: `kubectl -n empresa-demo get secret demo-admin -o jsonpath='{.data.PASSWORD}' \| base64 -d` | Cambiar la contraseña al cerrar la entrega |
| Kubernetes, solo lectura | Ver recursos y logs de todos los namespaces y usar `kubectl top`. No puede leer Secrets, modificar, abrir terminales ni reenviar puertos | Con el kubeconfig de administrador y el túnel abierto, desde `cluster/scripts/`: `TEAMS=entrega ./30-rbac-readonly.sh` y después `DURATION=<horas>h KUBE_SERVER=https://127.0.0.1:6443 ./31-make-kubeconfig.sh entrega`. Genera `kubeconfig-entrega.yaml` | El token caduca solo. Para cortarlo antes: `kubectl -n hc-access delete serviceaccount team-entrega` y `kubectl delete clusterrolebinding team-entrega-view` |
| Túnel IAP (Google Cloud) | Llegar a la API de Kubernetes desde su computadora | `gcloud projects add-iam-policy-binding <proyecto> --member=user:<correo> --role=roles/iap.tunnelResourceAccessor` (ver [`cluster/README.md`](cluster/README.md), «Acceso de los equipos a la API») | El mismo comando con `remove-iam-policy-binding` |
| Jenkins, lectura | Ver jobs y resultados | Hoy no hay usuario de entrega: se agrega en `jenkins/casc.yaml` con el rol `read`, su contraseña en `jenkins/.env` y se reinicia Jenkins | Quitarlo de `casc.yaml` y reiniciar |

**Nunca** se entrega el kubeconfig de administrador ni acceso SSH a la VM: con cualquiera de los dos se administra el clúster completo.

### Apagado, encendido y horario automático (`hc-testing`)

Para conservar créditos de GCP, la VM se apaga fuera del horario laboral. Con `gcloud compute instances stop`, k3s y PostgreSQL reciben `SIGTERM` para un apagado ordenado, y todos los volúmenes persistentes (PVC) se conservan en el disco `pd-balanced`. Como testing y producción comparten la VM, el horario aplica a los dos.

```bash
# Apagar la VM (deja de cobrar CPU y RAM; conserva el disco y la IP estática)
make testing-down

# Encender la VM y esperar a que el nodo de k3s vuelva a Ready
KUBECONFIG=platform/deploy/cluster/scripts/kubeconfig-admin.yaml make testing-up
```

Horario automático (GCP Instance Schedule):
- Encendido: lunes a viernes, 08:00 (`America/Mexico_City`).
- Apagado: lunes a viernes, 22:00 (`America/Mexico_City`).
- Fines de semana: apagado. Si se necesita, se enciende a mano con `make testing-up`.

```bash
# Aplicar el horario por defecto
make testing-schedule

# Quitar el horario automático
ACTION=remove make testing-schedule
```

> **Aviso a los equipos:** si necesitas trabajar fuera de horario, ejecuta `make testing-up` y apaga la VM con `make testing-down` al terminar.

### Costos

Corte del 6 de diciembre de 2026. Proyecto `<proyecto GCP>`, zona `us-central1-a`. Tarifas públicas estándar de Compute Engine en `us-central1`, en USD. El ID del proyecto y la IP se entregan por el canal privado.

| Recurso | Especificación | Con la VM encendida | Con la VM apagada |
|---|---|---|---|
| Cómputo (`hc-testing`) | `e2-standard-4` (4 vCPU, 16 GB de RAM) | $0.1340 por hora | $0.00 |
| Disco persistente | `pd-balanced`, 60 GB | $0.10 por GB al mes ($6.00 al mes) | $6.00 al mes |
| IP externa estática (`hc-testing-ip`) | `<IP estática>` (`us-central1`) | $0.005 por hora | $0.010 por hora |

| Escenario | Horas al mes encendida | Cómputo | Disco (60 GB) | IP estática | Total al mes (USD) | Ahorro |
|---|---:|---:|---:|---:|---:|---:|
| **24/7, sin apagado** | 730 h | $97.83 | $6.00 | $3.65 | **$107.48** | — |
| **L-V 08:00–22:00 (14 h al día)** | ~308 h | $41.28 | $6.00 | $5.76 | **$53.04** | **50.7 %** |
| **L-V 08:00–20:00 (12 h al día)** | ~264 h | $35.38 | $6.00 | $5.98 | **$47.36** | **55.9 %** |

- GCP cobra la IP estática a $0.005 por hora mientras la VM está encendida y a $0.01 por hora mientras está apagada (como máximo, unos $7.30 al mes si queda apagada todo el mes).
- **Persistencia tras apagar y encender:** se probó `make testing-down`, luego `KUBECONFIG=... make testing-up`, y después se revisaron los PVC y las bases de datos de `empresa-demo`. Los volúmenes siguieron en `Bound` y los datos de PostgreSQL se conservaron.
- **Horario comunicado a los equipos:** lunes a viernes, de 08:00 a 22:00 (`America/Mexico_City`). Fuera de él, cualquier integrante con acceso puede encender la VM con `make testing-up` y apagarla con `make testing-down`.

### Runbooks de operación

- Despliegue y acceso a testing: [`docs/runbooks/deploy-testing.md`](../../docs/runbooks/deploy-testing.md)
- Despliegue a producción con aprobación manual: [`docs/runbooks/despliegue-produccion.md`](../../docs/runbooks/despliegue-produccion.md)
- Rollback de un despliegue: [`docs/runbooks/rollback.md`](../../docs/runbooks/rollback.md)
- Migraciones compatibles con el rollback: [`docs/runbooks/migraciones-compatibles.md`](../../docs/runbooks/migraciones-compatibles.md)
- Qué hacer si la plataforma falla: [`docs/runbooks/falla-plataforma.md`](../../docs/runbooks/falla-plataforma.md)
- Jenkins: [`docs/runbooks/jenkins.md`](../../docs/runbooks/jenkins.md)
- Alta manual de empresa: [`docs/runbooks/alta-empresa.md`](../../docs/runbooks/alta-empresa.md)
- Alta automática y verificación E2E: [`cluster/README-provisioning.md`](cluster/README-provisioning.md) y [`cluster/e2e-tenant-provisioning.md`](cluster/e2e-tenant-provisioning.md)
- Escalado de un stack: [`docs/runbooks/escalado.md`](../../docs/runbooks/escalado.md)
- Suspender y reactivar un stack: [`docs/runbooks/suspension-reactivacion.md`](../../docs/runbooks/suspension-reactivacion.md)
- Respaldos y restauración de las bases de datos: [`docs/runbooks/respaldos-restauracion.md`](../../docs/runbooks/respaldos-restauracion.md)
- Plan de contingencia de la demo: [`docs/runbooks/demo-contingencia.md`](../../docs/runbooks/demo-contingencia.md)

### Decisiones aplicadas

- Broker NATS con JetStream, GHCR y k3s en una VM de Google Cloud: ADR-87 / D-19 (propuesta pendiente de aprobación).
- **Ingress:** Traefik (incluido en k3s), porque ingress-nginx se retiró en marzo de 2026. Detalle y cómo cambiarlo en `cluster/README.md`.
- **TLS:** cert-manager con Let's Encrypt; DNS con DuckDNS (`<dominio>` y sus subdominios).
- **BD de Plataforma:** PostgreSQL 16, como el resto (el directorio de empresas es relacional: subdominio único, estados y dominios).
- El frontend es global: se despliega aparte (`hc-frontend`) y no va en el chart por empresa.

### Reglas del monorepo

Trabaja **solo dentro de esta carpeta**. Si necesitas tocar otra, abre un PR separado o coordínate con sus dueños. Guía: [`CONTRIBUTING.md`](../../CONTRIBUTING.md).

---

<a name="english"></a>
## English

### Responsibility

**Does:**
- **Local environment** (`local/`): the compose file that brings up the full stack on every team member's machine, the `podman kube play` fallback and the Jenkins service (`ci` profile).
- **Cluster** (`cluster/`): k3s on a Google Cloud VM with Traefik, cert-manager and metrics-server; read-only accounts; shutdown, startup and schedule; and the tools to create, suspend and resume companies.
- **Helm charts** (`helm/`): `hc-stack`, one company's stack (one Django service with its own PostgreSQL per file in `services/`, NATS, Mailpit or SMTP, ingress, network isolation, quotas, backups and the suspension page), and `hc-frontend`, the global frontend.
- **CI/CD** (`Jenkinsfile*`, `jenkins/`): Jenkins as code, this folder's CI, deployment, company provisioning and security scans.
- **Secrets, security and resources** (`secrets/`, `security/`, `resources/`).

**Does not:** hold service code, the gateway (`platform/gateway/`) or the frontend. Each team only contributes `helm/stack/services/<their-service>.yaml`.

### Environments

| Environment | Where | URLs |
|---|---|---|
| Local | Each member's machine (`make up`) | `http://localhost:<port>` |
| Testing | k3s cluster on the `hc-testing` VM (Google Cloud) | `https://testing.<domain>` and `https://<company>.testing.<domain>` (**no DNS today**) |
| Production | The same k3s cluster | `https://<domain>` (public site) and `https://<company>.<domain>` (Service Desk and API), Let's Encrypt certificates |

`<domain>` is the project's DuckDNS domain; it is not written in the repository and is handed over through the private channel. Both cloud environments share the VM, ingress and cert-manager; the domain and each installation's namespace (`<company>-testing`, `<company>-production`; the sample company uses `empresa-demo`) keep them apart. The VM runs on a schedule (Mon–Fri 08:00–22:00, `America/Mexico_City`): outside it, **no** cloud environment answers until someone runs `make testing-up`.

### Deployment diagram

See the Mermaid diagram above. Teams push to GitHub; Jenkins builds and pushes `ghcr.io/help-chair/hc-<service>:<SHA>`; Platform deploys with the `deploy-testing` job or company provisioning (`Jenkinsfile.provision`) through the Google IAP tunnel; DuckDNS points `<domain>` and its subdomains to the VM; Traefik serves HTTPS with cert-manager certificates and routes `/` to the frontend and `/api/<service>/v1` to each service. The Kubernetes API is never exposed to the internet.

### Commands (from the repository root)

`make up | down | logs | reset | health | demo-seed` (local) · `make kube-build | kube-up | kube-down | kube-reset` (fallback) · `make compose-check | helm-check | deploy-check` (validation) · `make testing-up | testing-down | testing-schedule | testing-tls | testing-dns | testing-verify` (VM and cluster) · `make testing-images | testing-deploy | testing-rollback | testing-reset` (deployment) · `make tenant-create | tenant-provision | tenant-admin-initialize | tenant-suspend | tenant-resume | tenant-status` (companies) · `make security-deps | security-images | security-zap`. `make help` lists them all.

### CI/CD

Jenkins runs as a container (`ci` profile of `local/compose.yaml`), configured as code in `jenkins/`. Jobs: one multibranch job per service (lint, test, build, push), this folder's CI (`platform/deploy/Jenkinsfile`), `deploy-testing` (`Jenkinsfile.deploy`, manual), company provisioning (`Jenkinsfile.provision`, manual) and `security` (`Jenkinsfile.security`, manual and every Monday around 06:00, Jenkins server time). The Jenkins image pins Helm 3.16.4 and kubectl 1.35.0.

### Versions and releases

This folder uses SemVer with `platform-deploy/vX.Y.Z` tags on `main`. Current version: `v1.0.0`, chart `hc-stack` 1.0.0 (`hc-frontend` stays at 0.1.0). Images are deployed by commit SHA, never `latest`. To release: bump the chart if `helm/stack/` changed, merge `develop` → `main`, push an annotated tag on `main`, run `helm package platform/deploy/helm/stack -d dist/` and create the GitHub Release with the notes and the `.tgz`.

### Handing over URLs, credentials and access

Nothing goes into the repository (passwords, tokens, kubeconfigs, `jenkins/.env`). URLs and credentials are sent **through a private channel** agreed with the recipient, and every access expires or is revoked at the end. Access that Platform can grant: the sample company's administrator (`admin@demo.help-chair.test`, password in the `demo-admin` Secret), a read-only kubeconfig (`TEAMS=entrega ./30-rbac-readonly.sh`, then `./31-make-kubeconfig.sh entrega` with an expiring token), the IAP tunnel role in Google Cloud and, if needed, a read-only Jenkins user added to `casc.yaml`. Never hand over the admin kubeconfig or SSH access to the VM.

### Costs

As of 6 December 2026: `e2-standard-4` VM, 60 GB `pd-balanced` disk and a static IP in `us-central1`. Estimated monthly cost: $107.48 running 24/7, $53.04 on the Mon–Fri 08:00–22:00 schedule (50.7 % less) and $47.36 on 08:00–20:00 (55.9 % less). Persistent volumes and PostgreSQL data survive a shutdown and startup.

### Decisions applied

NATS with JetStream, GHCR and k3s on a Google Cloud VM (ADR-87 / D-19, proposal pending approval). **Ingress:** Traefik (bundled with k3s) because ingress-nginx was retired in March 2026. **TLS:** cert-manager with Let's Encrypt and DuckDNS. Platform DB: PostgreSQL 16. The frontend is global and is deployed separately.

### Monorepo rules

Work **only inside this folder**. If you must change another one, open a separate PR or coordinate with its owners. Guide: [`CONTRIBUTING.en.md`](../../CONTRIBUTING.en.md).
