# Plan de contingencia de la demo

Qué hacer si falla internet o la nube durante la demo. Relacionado con el issue #375.

> **Estado:** este plan reúne lo que ya está documentado en el repo. Falta grabar el video de respaldo y verificar `make up` en una máquina limpia con Fedora (ver "Pendientes").

## Tres niveles de respaldo

| Nivel | Dónde corre la demo | Cuándo se usa |
|---|---|---|
| A. Producción | Ambiente de producción en la nube | Es el plan normal |
| B. Testing | Empresa de ejemplo `empresa-demo` en el clúster de testing | Si producción falla pero la nube responde |
| C. Local | `make up` en una laptop, con datos de ejemplo | Si falla internet o la nube |
| Video | Grabación del recorrido en producción | Si ninguno de los anteriores sirve |

**Regla de corte:** si el nivel actual no responde en 2 minutos, se pasa al siguiente sin intentar arreglarlo en vivo.

## Lista de verificación, una hora antes

**Nube**
- [ ] El clúster de testing está encendido: `make testing-up` (si estaba apagado para ahorrar crédito, tarda unos minutos en quedar listo).
- [ ] Los servicios de `empresa-demo` responden: `SMOKE_NAMESPACE=empresa-demo bash platform/deploy/smoke-ready.sh`.
- [ ] La URL de producción y la de testing abren desde la red donde se hará la demo.

**Local**
- [ ] Podman (o Docker) está encendido y las imágenes ya están construidas (la primera vez `make up` tarda varios minutos).
- [ ] `make up` y luego `make health`: los 6 servicios devuelven 200.
- [ ] Los datos de ejemplo están cargados (ver "Datos de ejemplo").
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

## Datos de ejemplo

Cada servicio carga sus datos de ejemplo con su propio comando; las instrucciones están en el README de cada uno:

- Eventos: `python manage.py seed_demo` (según `frontend/docs/events/README.md`).
- Problemas: `make seed` en `services/problems` (requiere `CONFIRM_DEMO=1`).
- Conocimiento: `make seed` en `services/knowledge` (requiere `CONFIRM_DEMO=1`).
- Accesos: `make seed` carga el catálogo de roles.

## Valores de prueba (reemplazar cuando exista el clúster)

Para ensayar el plan antes de tener el clúster a la mano. Son valores de ejemplo; se cambian por los reales:

| Dato | Valor de prueba | Valor real |
|---|---|---|
| IP de testing | `203.0.113.10` (IP de documentación) | La IP estática de la VM `hc-testing` |
| URL de testing | `http://empresa-demo.203.0.113.10.sslip.io` | `http://empresa-demo.<IP real>.sslip.io` |
| Namespace de la demo | `empresa-demo` | El mismo |

## Pendientes

- [ ] Grabar el video corto del recorrido en producción y guardarlo (responsable: por definir).
- [ ] Verificar `make up` en una máquina limpia con Fedora y los datos cargados; registrar el resultado en el issue #375.
- [ ] Confirmar la URL y la IP de testing con Plataforma.
- [ ] Un ensayo completo del plan (mínimo 2 ensayos, según el ROADMAP).
