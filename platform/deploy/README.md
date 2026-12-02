# platform/deploy

[English below ↓](#english)

> Infraestructura de despliegue de Help Chair: entorno local, clúster de testing y chart de Helm por empresa. / Help Chair deployment infrastructure: local environment, testing cluster and per-company Helm chart.

| | |
|---|---|
| **Equipo / Team** | Plataforma / Platform (Equipo 7) |
| **Práctica ITIL v4 / ITIL v4 practice** | Deployment Management / Infrastructure and Platform Management |
| **Contratos / Contracts** | `contracts/` |

## Español

### Responsabilidad
**Hace:**
- **Entorno local** (`local/`): el compose que levanta el stack completo en la máquina de cada integrante, y el plan B con `podman kube play`.
- **Clúster de testing** (`cluster/`): scripts y runbook de k3s en una VM de Google Cloud, con ingress, metrics-server, accesos de solo lectura por equipo y apagado y encendido para controlar costos.
- **Chart de Helm** (`helm/stack/`): la plantilla reutilizable del stack de una empresa (un servicio con su PostgreSQL por archivo de `services/`, broker, Mailpit, ingress, aislamiento y cuotas).

**No hace:** no contiene el código de los servicios, ni del gateway (`platform/gateway/`), ni del frontend. Cada equipo aporta solo `helm/stack/services/<su-servicio>.yaml`.

### Mapa

| Carpeta | Para qué | Empieza por |
|---|---|---|
| [`local/`](local/README.md) | `make up`, `down`, `logs`, `reset`; límites de recursos; plan B | `make up` |
| [`cluster/`](cluster/README.md) | Crear y operar el clúster de testing | `scripts/00-gcp-create-vm.sh` |
| [`helm/stack/`](helm/stack/README.md) | Desplegar el stack de una empresa; cómo agregar un servicio | `make helm-check` |

### Comandos desde la raíz del repositorio

| Comando | Qué hace |
|---|---|
| `make up` · `down` · `logs` · `reset` · `health` | Entorno local |
| `make kube-build` · `kube-up` · `kube-down` · `kube-reset` | Plan B del entorno local |
| `make compose-check` | Valida el compose, los manifiestos de kube play y que estén al día |
| `make helm-check` | `helm lint` + `helm template` de dev, testing y production (y kubeconform) |
| `make deploy-check` | Las dos anteriores: lo mismo que ejecuta Jenkins |
| `make testing-down` · `testing-up` | Apaga y enciende la VM de testing |

### CI en Jenkins

`platform/deploy/Jenkinsfile` sigue la lógica de `platform/templates/Jenkinsfile.template` (checkout explícito, filtro por carpeta, primer build y `FORCE_CI`; ver `platform/templates/README-jenkins.md`). Etapas: **Herramientas** (falla pronto si falta algo) → **Scripts del clúster** (ShellCheck) → **Compose y plan B** (`make compose-check`) → **Helm** (`make helm-check`). Se ejecuta cuando cambia `platform/deploy/**` o el `Makefile` de la raíz.

| Configuración del job multibranch | Valor |
|---|---|
| Origen | `help-chair/help-chair` (el mismo del resto de los jobs) |
| Script Path | `platform/deploy/Jenkinsfile` |
| Parámetro | `FORCE_CI` (por defecto `false`) |

**Herramientas que debe tener el agente** (además de Git, Make, `uv` y Python 3.12 de la plantilla): `helm` (4.x), `kubeconform` y `shellcheck`. En CI **no se omite ninguna validación**: con `REQUIRE_KUBECONFORM=true`, si falta `kubeconform` el build falla. En el laboratorio descrito en `README-jenkins.md` hay Git, Make, uv, Python y Podman, pero **no** `helm`: Plataforma debe instalarlos en el agente (binarios oficiales o paquetes) antes del primer build.

Validar la sintaxis del archivo con el linter de Jenkins (token API de Jenkins, igual que en la guía de la plantilla):

```bash
read -r -p 'URL de Jenkins: ' JENKINS_URL
read -r -p 'Usuario de Jenkins: ' JENKINS_USER
curl --fail-with-body --user "$JENKINS_USER" \
  --form 'jenkinsfile=<platform/deploy/Jenkinsfile' \
  "${JENKINS_URL%/}/pipeline-model-converter/validate"
```

Debe responder `Jenkinsfile successfully validated.`. Lo que sí se comprobó localmente: las llaves del archivo, que contiene las mismas opciones que la plantilla, y que los cuatro comandos de las etapas pasan en un entorno con esas herramientas. **No** se ejecutó en un Jenkins real.

### Verificación después del despliegue de testing (Issue #98)

El job `hc-deploy-testing` se lanza a mano con el `IMAGE_TAG` publicado para los seis servicios y el `NAMESPACE` de la empresa de pruebas. Tras Helm, consulta `/health/ready` de los seis Services de Kubernetes a través del túnel IAP. Si todos responden con HTTP 2xx, ejecuta el [camino feliz de Playwright](../../frontend/e2e/README.md) contra `http://<namespace>.<TESTING_IP>.sslip.io`. Una falla de smoke o E2E deja el job en fallo.

| Configuración de Jenkins | Uso |
|---|---|
| `GCP_PROJECT_ID`, `TESTING_IP` | Proyecto del túnel IAP e IPv4 pública de la VM de testing |
| `TESTING_FRONTEND_SERVICE` | DNS del Service del frontend ya desplegado, por ejemplo `frontend.frontend.svc.cluster.local`. Debe servir en el puerto 8080 y el frontend debe usar `BASE_DOMAIN=<TESTING_IP>.sslip.io`. |
| `ghcr-push` | Usuario y token con acceso de lectura a las imágenes de GHCR |
| `gcp-deployer-key`, `kubeconfig-deployer` | Credenciales de archivo para el túnel IAP y el namespace de pruebas; el token del kubeconfig caduca |
| `e2e-testing-user` | Usuario y contraseña de una cuenta activa de pruebas con permiso `tickets:atender` en ese namespace |

[La plantilla de configuración de Jenkins](jenkins/.env.example) lista las variables que consume JCasC. El agente que ejecuta este job debe usar la [imagen de Jenkins de Plataforma](jenkins/Dockerfile) o contar con Node.js 22, npm y las librerías de Chromium. El job descarga la versión de Chromium que corresponde al lockfile del frontend. Para el smoke local simulado, ejecuta `bash platform/deploy/test-smoke-local.sh` desde la raíz.

En el build de Jenkins, **Artifacts** contiene `smoke-ready.log` y, si Playwright alcanza a generarlos, `frontend/playwright-report/index.html`, `frontend/test-results/e2e-junit.xml` y las capturas o videos de fallo. Jenkins también publica el XML en **Test Result**. El job oculta las credenciales en los reportes y desactiva las trazas de Playwright, que pueden incluir datos de sesión.

### Decisiones aplicadas
- Broker NATS con JetStream, GHCR, k3s en una VM de Google Cloud: ADR-87 / D-19 (propuesta pendiente de aprobación).
- **Ingress:** Traefik (incluido en k3s), porque ingress-nginx se retiró en marzo de 2026. Detalle y cómo cambiar en `cluster/README.md`.
- **BD de Plataforma:** PostgreSQL 16, como el resto (el directorio de empresas es relacional: subdominio único, estados, dominios).
- El frontend es global: se despliega aparte y no va en el chart por empresa.

### Reglas del monorepo
Trabaja **solo dentro de esta carpeta**. Si necesitas tocar otra, abre un PR separado o coordínate con sus dueños. Guía: [`CONTRIBUTING.md`](../../CONTRIBUTING.md).

---

<a name="english"></a>
## English

### Responsibility
**Does:**
- **Local environment** (`local/`): the compose file that brings up the full stack on every team member's machine, plus the `podman kube play` fallback.
- **Testing cluster** (`cluster/`): scripts and runbook for k3s on a Google Cloud VM, with ingress, metrics-server, read-only access per team and a shutdown/startup procedure to control costs.
- **Helm chart** (`helm/stack/`): the reusable template of one company's stack (one service with its own PostgreSQL per file in `services/`, broker, Mailpit, ingress, isolation and quotas).

**Does not:** hold service code, the gateway (`platform/gateway/`) or the frontend. Each team only contributes `helm/stack/services/<their-service>.yaml`.

### Map
See the table above: `local/`, `cluster/` and `helm/stack/` each have their own README (Spanish).

### Commands (from the repository root)
`make up | down | logs | reset | health` (local) · `make kube-build | kube-up | kube-down | kube-reset` (fallback) · `make helm-check` · `make testing-down | testing-up`.

### Decisions applied
NATS with JetStream, GHCR and k3s on a Google Cloud VM (ADR-87 / D-19, proposal pending approval). **Ingress:** Traefik (bundled with k3s) because ingress-nginx was retired in March 2026. Platform DB: PostgreSQL 16. The frontend is global and is deployed separately.

### Monorepo rules
Work **only inside this folder**. If you must change another one, open a separate PR or coordinate with its owners. Guide: [`CONTRIBUTING.en.md`](../../CONTRIBUTING.en.md).
