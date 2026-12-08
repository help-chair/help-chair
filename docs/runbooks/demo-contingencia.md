# Plan de contingencia de la demo

Qué hacer si falla internet o la nube durante la demo. Relacionado con el issue #375.

> **Estado:** el recorrido local (nivel C) se probó de punta a punta el 07/12/2026 con `make up`, `make demo-seed` y el frontend en modo desarrollo, y de esa prueba salió el video de respaldo. Falta verificar `make up` en una máquina limpia con Fedora y grabar el recorrido en producción cuando exista (ver "Pendientes").

## Tres niveles de respaldo

| Nivel | Dónde corre la demo | Cuándo se usa |
|---|---|---|
| A. Producción | Ambiente de producción en la nube | Es el plan normal |
| B. Testing | Empresa de ejemplo `empresa-demo` en el clúster de testing | Si producción falla pero la nube responde |
| C. Local | `make up` en una laptop, con datos de ejemplo | Si falla internet o la nube |
| Video | Grabación del recorrido (hoy: el local con datos de ejemplo) | Si ninguno de los anteriores sirve |

**Regla de corte:** si el nivel actual no responde en 2 minutos, se pasa al siguiente sin intentar arreglarlo en vivo.

## Lista de verificación, una hora antes

**Nube**
- [ ] El clúster de testing está encendido: `make testing-up` (si estaba apagado para ahorrar crédito, tarda unos minutos en quedar listo).
- [ ] Los servicios de `empresa-demo` responden: `SMOKE_NAMESPACE=empresa-demo bash platform/deploy/smoke-ready.sh`.
- [ ] La URL de producción y la de testing abren desde la red donde se hará la demo.

**Local**
- [ ] Podman (o Docker) está encendido y las imágenes ya están construidas (la primera vez `make up` tarda varios minutos).
- [ ] `make up` y luego `make health`: los 6 servicios devuelven 200.
- [ ] Los datos de ejemplo están cargados: `make demo-seed DEMO_ADMIN_PASSWORD=<clave>` (ver "Datos de ejemplo").
- [ ] El Service Desk abre en http://empresa-demo.localhost:5173 con `cd frontend && npm ci && npm run dev` (ver "Nivel local paso a paso").
- [ ] Mailpit abre en http://127.0.0.1:8025 si la demo incluye correos.

**Respaldo de video y equipo**
- [ ] El video está copiado en la laptop de la demo y se reproduce sin internet.
- [ ] Una segunda persona tiene el video y puede proyectarlo.
- [ ] Laptop cargada y con cargador; hotspot del celular como red alternativa.
- [ ] Las cuentas de la demo están anotadas en un lugar privado (no en el repo).

## Recorrido de la demo

Es el mismo en producción y testing (según el ROADMAP, la demo empieza en la landing):

1. Landing y registro de una empresa.
2. Correo de verificación.
3. Progreso del alta y stack nuevo.
4. Activación de la cuenta del administrador.
5. Login y asistente de onboarding.
6. Primer ticket.

**Limitación del nivel local:** el gateway todavía no tiene contenedor en el compose (lo dice `platform/deploy/local/README.md`), así que el registro de empresas no se puede mostrar en local. En local se muestra el Service Desk con datos de ejemplo (pasos 5 y 6 y los tableros).

### Nivel local paso a paso

1. `make up` y `make health` (los 6 servicios en 200).
2. `make demo-seed DEMO_ADMIN_PASSWORD=<clave>`. Carga el catálogo de roles, los SLA y eventos de Eventos, 4 incidentes, los problemas y la base de conocimiento de ejemplo, y crea `admin@demo.help-chair.test` como administrador. La clave se anota en un lugar privado, nunca en el repo. Es idempotente: repetirlo no duplica datos.
3. Frontend: `cd frontend && npm ci && npm run dev`, y abrir **http://empresa-demo.localhost:5173**.

   **No uses el contenedor `frontend` de `make up` (puerto 8080) para la demo:** su nginx solo sirve archivos y no reenvía `/api/...` a los servicios (en el clúster lo hace el ingress). El servidor de desarrollo de Vite sí reenvía `/api/<servicio>` a los puertos 8001 a 8006.
4. Entrar con el administrador de demo y seguir el recorrido.

## Datos de ejemplo

Cada servicio carga sus datos de ejemplo con su propio comando; las instrucciones están en el README de cada uno:

- **Todo junto en el stack local:** `make demo-seed DEMO_ADMIN_PASSWORD=<clave>` (desde la raíz, con `make up` corriendo).
- Por servicio, si hace falta repetir uno:
  - Eventos: `python manage.py seed_defaults` y `python manage.py seed_demo`.
  - Incidencias: `make seed` en `services/incidents` (4 incidentes de ejemplo).
  - Problemas: `make seed` en `services/problems` (requiere `CONFIRM_DEMO=1`).
  - Conocimiento: `make seed` en `services/knowledge` (requiere `CONFIRM_DEMO=1`).
  - Accesos: `make seed` carga el catálogo de roles.

## Direcciones

| Nivel | Service Desk | Cuenta |
|---|---|---|
| B. Testing | https://empresa-demo.testing.help-chair.duckdns.org (sitio público: https://testing.help-chair.duckdns.org) | `admin@demo.help-chair.test`; la clave está en el Secret `demo-admin` del namespace `empresa-demo` |
| C. Local | http://empresa-demo.localhost:5173 | `admin@demo.help-chair.test`; la clave es la que se dio a `make demo-seed` |

Detalles de testing (IP, certificados, encendido): `deploy-testing.md`, secciones 12 y 13. Si testing está apagado para ahorrar crédito, se enciende con `make testing-up`.

## Pendientes

- [x] Video corto del recorrido (nivel local, datos de ejemplo): login, dashboard, crear un ticket P1, escalarlo a Nivel 2, cerrarlo y recorrer los tableros. Se guarda fuera del repo; el enlace va en el issue #375.
- [ ] Regrabar el video en producción cuando exista ese ambiente.
- [ ] Verificar `make up` en una máquina limpia con Fedora y los datos cargados; registrar el resultado en el issue #375.
- [x] URL de testing confirmada (sección "Direcciones").
- [ ] Un ensayo completo del plan (mínimo 2 ensayos, según el ROADMAP).
