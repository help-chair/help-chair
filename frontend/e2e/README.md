# Pruebas de extremo a extremo (E2E) con Playwright (#154)

Validan en un navegador real que el camino feliz del Service Desk funciona de punta a punta. Corren en local sin backends y, en Jenkins, contra el ambiente de testing.

| Archivo | Qué es |
|---|---|
| [`../playwright.config.ts`](../playwright.config.ts) | Configuración: modo local o contra un ambiente, reportes y evidencias |
| [`camino-feliz.spec.ts`](camino-feliz.spec.ts) | Camino feliz (local y testing) |
| [`peticiones.spec.ts`](peticiones.spec.ts) | Peticiones: registrar, consultar y dar seguimiento al estado (#20; local y testing) |
| [`responsive.spec.ts`](responsive.spec.ts) | Diseño responsivo a 375, 768 y 1280 px (#157; solo en local) |
| [`sesion.ts`](sesion.ts) | Credenciales e inicio de sesión que comparten las pruebas |
| [`aislamiento.spec.ts`](aislamiento.spec.ts) | Aislamiento entre dos empresas por la interfaz y la API (#356; solo contra testing) |
| [`api-falsa.ts`](api-falsa.ts) | API simulada para el modo local (no se usa contra testing) |
| [`../Jenkinsfile`](../Jenkinsfile) | Etapa **E2E (testing)** |

## 1. Qué cubren

**Camino feliz** (`camino feliz: login, dashboard, crear incidente, escalarlo y cerrarlo`):

| Paso | Qué hace | Qué comprueba |
|---|---|---|
| Login | Entra con correo y contraseña; si aparece el asistente de configuración inicial, elige «Configurar después» | Se ve el menú del Service Desk |
| Dashboard | — | Se ve «Portal Unificado de Gestión de Servicios» |
| Crear incidente | Abre Incidencias → «Nuevo ticket» y registra uno con impacto alto y urgencia alta (P1) | El servicio le asigna un código y aparece como «Ticket abierto» |
| Triage y asignación | «Escalar» | Pasa a Nivel 2 (`assignment_group: nivel-2`) |
| Resolución | «Cerrar» | Queda «Ticket cerrado» (el servicio recorre `asignado → en_proceso → resuelto → cerrado`) |
| Persistencia | Sale, vuelve a entrar y abre Incidencias | El incidente sigue cerrado y en Nivel 2: los cambios quedaron en el servicio, no solo en pantalla |

Además, **`el login rechaza credenciales incorrectas`** usa un correo inexistente, para no sumar intentos fallidos a la cuenta de pruebas.

**Peticiones** (`peticiones.spec.ts`, #20): una petición de servicio de punta a punta, con el mismo usuario.

| Paso | Qué hace | Qué comprueba |
|---|---|---|
| Registrar | Peticiones → «Solicitar Periféricos», llena el formulario con un texto único `[E2E] …` y lo envía | Aviso «¡Listo! Tu petición fue enviada.»; la tarjeta aparece como «Nueva» con su folio (`REQ-XXXXXXXX`); el `servicio` que guardó la API es el de «Periféricos» en `GET /servicios/` |
| Consultar | Cola de atención → busca el folio | Un solo resultado, en la tabla, con el servicio y el estado «Nueva» |
| Seguimiento | Mis peticiones → «Cancelar petición REQ-…» con el motivo «La registré por error» | La tarjeta pasa a «Cancelada» y muestra el motivo; ya no ofrece cancelar |
| Persistencia | Sale, vuelve a entrar y abre Mis peticiones | Sigue cancelada con su motivo y con el mismo servicio: el cambio quedó en `services/requests` |

La petición termina cancelada, así que no deja trabajo pendiente en testing. El frontend busca por nombre, en el catálogo del backend (`GET /api/requests/v1/servicios/`), el id del servicio que se eligió en pantalla; `make seed` de `services/requests` da de alta los ocho servicios de la pantalla. La prueba revisa ese id contra el catálogo: los ids no siguen el orden de la pantalla (con la seed, el `2` es «Acceso a VPN corporativa»), así que mandar la posición haría fallar la prueba. El resto del ciclo (asignar, en proceso, resuelta, encuesta y cierre), que solo soporte puede hacer desde la API, lo cubre `services/requests/tests/test_flujo_peticion.py`.

**Diseño responsivo** (`responsive.spec.ts`, #157): la misma prueba corre a 375 × 812 (móvil), 768 × 1024 (tablet) y 1280 × 800 (escritorio). Solo corre en local con la API simulada; contra testing se omite.

| Paso | Qué comprueba |
|---|---|
| Menú lateral | En móvil y tablet, el menú está oculto y la hamburguesa lo abre como panel (`role="dialog"`) con el foco en **Cerrar menú**. Se cierra con `Escape` y al elegir **Incidencias**, y en los dos casos el foco vuelve a la hamburguesa. En escritorio, el menú es fijo y no hay hamburguesa. |
| Modal «Abrir ticket» | Se ve completo en la pantalla, incluido el botón **Crear ticket**, y el alta funciona. |
| Lista de incidentes | En escritorio, la tabla con el botón **Escalar** dentro de la ventana; en móvil y tablet, tarjetas (sin tabla). En los tres, escalar muestra su aviso. |
| En cada paso | Ni la página ni el contenedor principal tienen scroll horizontal. |

**Aislamiento entre empresas** (`aislamiento.spec.ts`, #356): comprueba que un usuario de la empresa A no ve nada de la empresa B. Necesita dos empresas desplegadas, así que solo corre contra testing: sin `E2E_BASE_URL` y `E2E_OTRA_EMPRESA_URL` se omite.

| Prueba | Qué hace | Qué comprueba |
|---|---|---|
| API | Entra en A por la API y usa ese token en B, en una ruta de lectura de cada servicio (Accesos, Eventos, Incidencias, Problemas, Knowledge y Peticiones) | Antes, que el token sí funciona en A (`/me` → 200). Después, que cada ruta de B responde 401, 403 o nada |
| Interfaz | Entra en A y, en el mismo navegador, abre B; luego intenta entrar en B con la cuenta de A | B muestra «Inicia sesión», no el menú. Accesos de B responde 401 o 403 al login y se ve el aviso de error |

Un 2xx en B es una fuga. Cualquier otra respuesta (404, 5xx, redirección) tampoco demuestra el aislamiento y hace fallar la prueba, para que alguien la revise. El reporte HTML adjunta `aislamiento-api.json` con el estado de cada ruta.

No cubre lo que no se ve desde el navegador: que un pod de A no alcance los servicios de B lo prueba `make test-isolation` ([`platform/deploy/cluster/test_isolation.py`](../../platform/deploy/cluster/test_isolation.py)), y el alta de las empresas, [`run_provisioning_e2e.py`](../../platform/deploy/cluster/tests/run_provisioning_e2e.py).

## 2. Correrlas en local (sin backends)

```bash
cd frontend
npm ci
npm run e2e:install   # una sola vez: descarga Chromium
npm run e2e           # corre las pruebas (levanta vite solo)
npm run e2e:ui        # modo visual, paso a paso
npm run e2e:report    # abre el último reporte HTML
```

Sin `E2E_BASE_URL`, Playwright levanta `vite` y abre `http://empresa-demo.localhost:5173`. `*.localhost` resuelve a `127.0.0.1`, así que la app se comporta como el subdominio de una empresa. La API se simula dentro del navegador (`api-falsa.ts`), con la forma de los contratos y las transiciones reales de Incidencias. El usuario local es `agente.e2e@empresa-demo.test` (rol Agente N2).

## 3. Correrlas contra testing desde tu máquina

PowerShell:

```powershell
cd frontend
$env:E2E_BASE_URL = 'http://empresa-demo.<IP>.sslip.io'
$env:E2E_USER = '<correo del usuario de pruebas>'
$env:E2E_PASSWORD = '<contraseña>'
npm run e2e
```

Bash:

```bash
cd frontend
E2E_BASE_URL=http://empresa-demo.<IP>.sslip.io E2E_USER='<correo>' E2E_PASSWORD='<contraseña>' npm run e2e
```

Con `E2E_BASE_URL` no se usa la API simulada: responden Accesos, Eventos e Incidencias del ambiente.

Para la prueba de aislamiento agrega la URL de una segunda empresa (`$env:E2E_OTRA_EMPRESA_URL` en PowerShell). `E2E_USER` y `E2E_PASSWORD` siguen siendo de la primera:

```bash
E2E_BASE_URL=http://empresa-demo.<IP>.sslip.io E2E_OTRA_EMPRESA_URL=http://<otra-empresa>.<IP>.sslip.io \
  E2E_USER='<correo>' E2E_PASSWORD='<contraseña>' npx playwright test aislamiento
```

## 4. En Jenkins

La etapa **E2E (testing)** de `frontend/Jenkinsfile` corre:

- **sola en `develop`**, en cuanto Plataforma define la variable global `HC_TESTING_URL` (antes se omite y no rompe el build);
- **en cualquier rama, a mano**: *Build with Parameters* → marca `RUN_E2E` (y, si quieres otra URL, llena `E2E_BASE_URL`).

La prueba de aislamiento corre dentro de la misma etapa cuando hay una segunda empresa: el parámetro `OTRA_EMPRESA_URL` o, si está vacío, la variable global `HC_TESTING_OTRA_EMPRESA_URL`. Sin ninguna de las dos se omite y el log lo dice.

Pasos de la etapa:
1. Instala dependencias si la etapa de CI no corrió.
2. Descarga Chromium (la primera vez).
3. Corre `npm run e2e` con la credencial `e2e-testing-user` (`E2E_USER` / `E2E_PASSWORD`, enmascaradas en el log).
4. Archiva el reporte siempre.

**Evidencias** (en el build → *Artifacts*):

| Archivo | Cuándo |
|---|---|
| `frontend/playwright-report/index.html` | Siempre: reporte con cada paso |
| `frontend/test-results/e2e-junit.xml` | Siempre: resultados en formato JUnit |
| `frontend/test-results/e2e/<prueba>/test-failed-1.png` | Si falla: captura de pantalla |
| `frontend/test-results/e2e/<prueba>/video.webm` | Si falla: video de la prueba |
| `frontend/test-results/e2e/<prueba>/trace.zip` | Si falla: traza; ábrela con `npx playwright show-trace trace.zip` o en https://trace.playwright.dev |

En CI cada prueba se reintenta una vez (`retries: 1`) para distinguir una falla real de una intermitente.

**Datos que deja en testing:** cada corrida crea un incidente `[E2E] <fecha> El proyector del aula 3 no enciende.` y lo deja cerrado. El contrato de Incidencias no tiene `DELETE`, así que se quedan como historial; se reconocen por el prefijo `[E2E]`.

## 5. Configuración externa (Plataforma), paso a paso

Hasta que esto exista, las pruebas corren en local, pero no en Jenkins contra testing.

### 5.1 Node y las librerías de Chromium en la imagen de Jenkins

La imagen actual (`platform/deploy/jenkins/Dockerfile`) solo trae `make` y `uv`. Agrega, antes de `USER jenkins`:

```dockerfile
USER root
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl \
 && curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
 && apt-get install -y --no-install-recommends nodejs \
 && npx -y playwright@1.65.1 install-deps chromium \
 && rm -rf /var/lib/apt/lists/*
```

- Node también lo necesitan las etapas que ya existen (`npm ci`, lint, pruebas, build).
- `install-deps` instala con `apt` las librerías del sistema que usa Chromium; por eso corre como `root`. El navegador lo descarga la propia etapa E2E como usuario `jenkins`.
- Usa la misma versión de Playwright que `frontend/package-lock.json`.
- Si `install-deps` no reconoce la versión de Debian de la imagen, la alternativa es un agente basado en `mcr.microsoft.com/playwright:v1.65.1-noble`.

### 5.2 Usuario de pruebas en la empresa de testing

Necesitas una cuenta **activa** con permiso `tickets:atender` (Agente N1, Agente N2 o Administrador).

**Hoy solo se puede activar la cuenta del administrador inicial.** Invitar usuarios desde «Gestión de Accesos» los deja en estado `invitado`, pero Accesos todavía no genera ni envía su enlace de activación (`services/access/core/users.py`). Mientras tanto:

1. Plataforma crea al administrador de la empresa de testing con `POST /internal/v1/bootstrap-admin` y su `PROVISIONER_TOKEN`, haciendo un `kubectl port-forward` al servicio `access`. Si la respuesta es 409, la empresa ya tiene administrador: usa esa cuenta. Los pasos de la llamada están en [`../docs/public/flujo-alta-empresa.md`](../docs/public/flujo-alta-empresa.md), sección 6. Los kubeconfig de los equipos son de solo lectura, así que este paso lo hace Plataforma.
2. Con el `token_activacion` de la respuesta, abre `http://empresa-demo.<IP>.sslip.io/activar?token=<token>` y define una contraseña de al menos 12 caracteres.
3. Comprueba que esa cuenta entra al Service Desk y abre Incidencias y Peticiones. Si aparece el asistente de configuración inicial, la prueba elige «Configurar después» sola.

Cuando Accesos envíe el enlace de las invitaciones, cambia a una cuenta **Agente N2** dedicada (`agente.e2e@…`). Tiene menos permisos que un administrador, que es lo recomendable para una credencial guardada en Jenkins.

### 5.3 Credencial y URL en Jenkins

1. En `platform/deploy/jenkins/.env.example` (y en tu `.env`, con los valores reales; el `.env` nunca se sube):

   ```bash
   # Pruebas E2E del frontend contra testing (frontend/e2e/README.md)
   HC_TESTING_URL=http://empresa-demo.<IP>.sslip.io
   # Segunda empresa para la prueba de aislamiento (#356); vacía = se omite
   HC_TESTING_OTRA_EMPRESA_URL=
   E2E_TESTING_USER=<correo del usuario de pruebas (paso 5.2)>
   E2E_TESTING_PASSWORD=
   ```

2. En `platform/deploy/jenkins/casc.yaml`, dentro de `jenkins:`, la variable global:

   ```yaml
   globalNodeProperties:
     - envVars:
         env:
           - key: "HC_TESTING_URL"
             value: "${HC_TESTING_URL:-}"
           - key: "HC_TESTING_OTRA_EMPRESA_URL"
             value: "${HC_TESTING_OTRA_EMPRESA_URL:-}"
   ```

3. En el mismo archivo, junto a `github-readonly` y `ghcr-push`, la credencial:

   ```yaml
   - usernamePassword:
       scope: GLOBAL
       id: "e2e-testing-user"
       description: "Usuario de pruebas E2E del frontend en testing"
       username: "${E2E_TESTING_USER}"
       password: "${E2E_TESTING_PASSWORD}"
   ```

4. Reconstruye y reinicia Jenkins (runbook [`docs/runbooks/jenkins.md`](../../docs/runbooks/jenkins.md)):

   ```bash
   docker compose -f platform/deploy/local/compose.yaml --profile ci up -d --build jenkins
   ```

5. Verifica:
   - en **Administrar Jenkins → Credentials** aparece `e2e-testing-user`;
   - en **Administrar Jenkins → System → Global properties** aparece `HC_TESTING_URL`.

### 5.4 Ambiente de testing estable

El Service Desk de la empresa de pruebas debe cargar en `HC_TESTING_URL`, con Accesos, Eventos e Incidencias publicados en el ingress. Esto pide lo mismo que la #152 (despliegue del frontend con `BASE_DOMAIN` y `frontend.externalName`): ver [`../docs/public/flujo-alta-empresa.md`](../docs/public/flujo-alta-empresa.md), sección 7, puntos 2 y 3.

### 5.5 Primera corrida

Jenkins → `hc-frontend` → rama `develop` → **Build with Parameters** → marca `RUN_E2E` → **Build**. Revisa la etapa **E2E (testing)** y los *Artifacts*.

## 6. Agregar pruebas

- Busca elementos por rol, etiqueta o texto visible (`getByRole`, `getByLabel`), como lo haría un usuario o un lector de pantalla. Así la prueba también vigila la accesibilidad.
- Usa datos únicos con el prefijo `[E2E]` y la fecha, para no chocar con otras corridas.
- Divide el flujo con `test.step`: el reporte muestra en qué paso falló.
- Si la prueba toca un endpoint nuevo, agrégalo a `api-falsa.ts` con la forma de su contrato, para que también corra en local.
