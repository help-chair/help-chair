# Runbook de operación de Problems — #269

Procedimiento para operar Problems en un stack de empresa del chart
[`platform/deploy/helm/stack`](../../../platform/deploy/helm/stack/README.md).
Cada paso dice qué se **ensayó** y qué sigue **sin verificar**. La evidencia del
ensayo del 7 dic 2026 está al final. Knowledge tiene su propio
[runbook](../../knowledge/docs/operation-runbook.md).

Este documento no cambia manifiestos compartidos, permisos del clúster ni la
[política GHCR](../../../platform/deploy/GHCR-POLICY.md). Para desplegar, revertir y
respaldar se siguen los runbooks de Plataforma:
[despliegue en testing](../../../docs/runbooks/deploy-testing.md),
[rollback](../../../docs/runbooks/rollback.md),
[respaldos y restauración](../../../docs/runbooks/respaldos-restauracion.md) y
[falla de plataforma](../../../docs/runbooks/falla-plataforma.md).
Aquí solo se agrega lo propio de Problems.

En los comandos, `<namespace>` y `<release>` son los del stack (por ejemplo
`empresa-demo`). El Deployment es `problems`, su contenedor `app`, el
initContainer `migrate` y la base `problems-db` (StatefulSet).

## 1. Estado de verificación

| Paso | Estado al 7 dic 2026 |
| --- | --- |
| Build de la imagen | Verificado en local (Docker, Mac M1) desde `develop` `515e267` más el cambio de `gunicorn.conf.py` de #269 |
| Publicación en GHCR | **No verificada.** La API anónima de GHCR responde `403 DENIED` para `help-chair/hc-problems`; la publicación desde Jenkins está pendiente de Plataforma |
| Pull desde el clúster | **No verificado** |
| Despliegue en testing | **No verificado**; nada de este documento se ejecutó en Kubernetes |
| Ensayos de operación | Verificados en local con los límites de #94 y datos sintéticos (sección 10) |

Cuando la imagen se publique, registrar en la tabla de la sección 9 el SHA, el
digest de GHCR y el job de Jenkins. Un tag explícito no acredita que la imagen
exista ni que el clúster pueda descargarla
([referencias de imagen](../../../platform/deploy/helm/README-testing-images.md)).

## 2. Entorno obligatorio

Los valores nunca se escriben en values, manifiestos, argumentos, logs ni
evidencia. En el clúster llegan del ConfigMap `problems-config` y del Secret
externo `problems-secret`
([sección del chart](../../../platform/deploy/helm/stack/README.md#secret-externo-obligatorio-de-problems-y-knowledge)).

| Variable | Formato | Origen en el chart | Si falta (ensayado) |
| --- | --- | --- | --- |
| `SECRET_KEY` | Texto privado no vacío | Secret externo | No arranca: sale con código 1 o 3 en 1–2 s, `Worker failed to boot` |
| `DATABASE_URL` | `postgres://usuario:contraseña@host:5432/bd`, con usuario y contraseña codificados como URI | Secret externo | No arranca. Una URL `sqlite://` también se rechaza |
| `ALLOWED_HOSTS` | Hosts separados por comas (el chart usa `*` porque el ingress filtra) | ConfigMap | No arranca |
| `JWKS_URL` | URL `http`/`https` del JWKS de Accesos | `services/problems.yaml` | **Arranca** y `/health/ready` da 200, pero toda petición autenticada da 503 `identidad_no_disponible` |
| `JWT_ISSUER` | Issuer de los tokens de Accesos (`help-chair-access`) | `services/problems.yaml` | Igual que `JWKS_URL` |
| `EMPRESA_ID` | Referencia de la empresa del stack | ConfigMap (`global.tenantId`) | Igual que `JWKS_URL` |

Opcionales, formatos y Compose: [README](../README.md#configuración-del-entorno-del-proceso)
y [guía `.env`](dotenv.md). La recurrencia agrega `PATTERNS_*` (sección 7).

- **`.env`:** Django y gunicorn lo cargan solo si existe junto a `manage.py`, sin
  pisar el entorno ya inyectado. `.dockerignore` lo excluye y las imágenes
  ensayadas no contienen `/app/.env`. En el clúster no se usa.
- **Trampa:** sin identidad completa el pod queda `Ready`. Después de cada
  despliegue no basta con `/health/ready`, hay que hacer una petición autenticada
  (paso 4 de la sección 6).

## 3. Migraciones

El initContainer `migrate` corre `python manage.py migrate --noinput` antes de
que arranque `app` (`migrate: true` en el chart). Si falla, el pod nuevo no pasa
de `Init` y, con `replicas: 1` y la estrategia por defecto, el pod anterior sigue
atendiendo.

```bash
kubectl -n <namespace> logs deploy/problems -c migrate
kubectl -n <namespace> exec deploy/problems -c app -- python manage.py migrate --check
kubectl -n <namespace> exec deploy/problems -c app -- python manage.py showmigrations --plan
```

`migrate --check` sale con 0 cuando no queda nada pendiente. Repetir `migrate`
es seguro (`No migrations to apply.`). No regenerar migraciones ni migrar hacia
atrás a mano: la vuelta atrás del esquema solo está ensayada con respaldo
(sección 6).

## 4. Salud, probes y logs

| Probe del chart | Ruta | Periodo | Fallos | Timeout |
| --- | --- | --- | --- | --- |
| startup | `/health/live` | 5 s | 30 | 3 s |
| liveness | `/health/live` | 15 s | 3 | 3 s |
| readiness | `/health/ready` | 10 s | 3 | 3 s |

- `live` solo comprueba el proceso: una caída de la BD **no** reinicia el pod.
- `ready` hace `SELECT 1`. Da 503 con `"database": "down"` si la BD no responde y
  el pod sale del Service hasta que vuelve.
- `ready` no comprueba tablas ni identidad: ver secciones 2 y 3.

```bash
kubectl -n <namespace> get pods -l app.kubernetes.io/name=problems
kubectl -n <namespace> logs deploy/problems -c app --since=15m
```

Los logs son JSON en stderr con `ts`, `level`, `logger`, `service` y `message`.
El access log solo trae método, estado y duración: sin URL, query, cabeceras,
cuerpos ni texto de excepciones. Al compartir logs no pegar entornos, DSN ni
tokens.

**Corrección de #269:** gunicorn 27 abre un socket de control en
`$HOME/.gunicorn`. El usuario `app` (UID 10001) no tiene `HOME` escribible y cada
arranque registraba `ERROR Control server error: [Errno 13] Permission denied`.
`gunicorn.conf.py` ahora pone `control_socket_disable = True`. El servicio no usa
ese socket: el cierre va por SIGTERM y la salud por los probes.

## 5. Cierre con SIGTERM

gunicorn es el PID 1 y recibe SIGTERM: deja de aceptar conexiones, termina las
peticiones en curso y sale con 0. `GRACEFUL_TIMEOUT` es 30 s y el chart da
`terminationGracePeriodSeconds: 35`, así que Kubernetes no necesita SIGKILL.

```bash
kubectl -n <namespace> get pod <pod> -o jsonpath='{.status.containerStatuses[0].lastState}'
```

Tras un reinicio, `exitCode` debe ser 0 y `reason` no debe ser `OOMKilled`.
Observación: el chart no tiene `preStop`, así que durante un rollout puede haber
peticiones rechazadas en el instante en que el endpoint todavía apunta al pod que
cierra. No se cambia aquí porque es un manifiesto compartido.

## 6. Cambio de imagen y vuelta atrás

### Antes

1. Confirmar que la imagen del SHA destino está publicada en GHCR (sección 9).
2. Ver si el cambio trae migraciones:
   `git diff --stat <sha_actual> <sha_nuevo> -- 'services/problems/*/migrations/*'`.
3. Si trae migraciones, sacar un respaldo `pg_dump -Fc` de `problems` y comprobar
   que restaura, con el procedimiento de
   [respaldos y restauración](../../../docs/runbooks/respaldos-restauracion.md)
   (`problems-db-backup`, PVC `problems-db-backups`, Secret `problems-secret`).
   Anotar la hora: lo que se escriba después no estará en el respaldo.

### Actualizar (un servicio a la vez)

4. Cambiar solo Problems con `serviceOverrides.problems.image.tag` y el
   `helm upgrade` del [runbook de despliegue](../../../docs/runbooks/deploy-testing.md).
   No actualizar Knowledge en el mismo paso (sección 8).
5. Verificar en orden: pod `Running` y `Ready`, `migrate --check` en 0, una
   lectura autenticada de `/api/problems/v1/problemas/` con 200 y logs sin `ERROR`.

### Volver atrás

- **Sin migraciones:** `helm rollback` según el [runbook de rollback](../../../docs/runbooks/rollback.md).
- **Con migraciones aditivas** (tablas o columnas nuevas): `helm rollback` de la
  imagen y dejar el esquema adelantado. Ensayado con `recurrence.0002`: la imagen
  anterior sobre el esquema nuevo responde `ready` 200 y la lista 200, sin
  perder datos. Revisar cada migración nueva antes de confiar en esto.
- **Si el esquema tiene que volver:** escalar con Leon2411/PabloH126, bajar
  `problems` a 0 réplicas, restaurar el respaldo y luego `helm rollback`. Ensayado:
  `pg_restore` regresa las migraciones y los datos al momento del respaldo, y
  **se pierde todo lo escrito después**.
- `migrate problems <anterior>` (migrar hacia atrás) **no está ensayado**: no usarlo.
- No hay rollback de datos sin respaldo verificado. No borrar PVC ni volúmenes.

## 7. Recurrencia programada

El detalle de cada pieza ya está documentado y aquí no se repite:
[recepción JetStream #38](recurrence-operation.md),
[despliegue del consumidor](broker-deployment.md),
[ingesta deduplicada](recurrence-ingestion.md),
[registro #41](registration.md) y
[launcher y plantilla](recurrence-scheduling.md).

**Programación autorizada.** El chart trae el CronJob `problems-recurrence`
(`recurrence.enabled`, `suspend: true` por defecto, `concurrencyPolicy: Forbid`,
`backoffLimit: 0`, horario en UTC). `schedule`, `threshold`, `windowDays` y
`policy` no tienen valores por defecto. Activarlo requiere:

1. Política, N, T y frecuencia aprobadas por los dueños de Problems y el acuerdo
   con Incidencias pendiente en #38. Este runbook no elige valores.
2. Imagen con #41 desplegada y migraciones al día (sección 3).
3. `helm upgrade` con `recurrence.enabled=true` y `recurrence.suspend=true`.
4. Una ejecución manual y revisar su salida:
   ```bash
   kubectl -n <namespace> create job --from=cronjob/problems-recurrence problems-recurrence-manual
   kubectl -n <namespace> wait --for=condition=complete job/problems-recurrence-manual --timeout=120s
   kubectl -n <namespace> logs job/problems-recurrence-manual
   ```
   La salida esperada es una línea `created=<n> linked=<n> closed=<n>`.
5. Quitar la suspensión con `recurrence.suspend=false` en los values y
   `helm upgrade`, no con `kubectl patch`, para que Helm siga siendo la fuente.

**Reintentos.** El Job no reintenta. Si una ejecución falla, la transacción se
revierte, el comando imprime solo `Scheduled registration failed; details
suppressed.` y sale con 1. El siguiente horario es el reintento: vuelve a evaluar
todo y no duplica (ensayado con BD caída, variable faltante y ejecuciones
simultáneas).

**Conflictos.**

| Señal | Qué hacer |
| --- | --- |
| Job fallido aislado | Esperar el siguiente horario; si se repite, revisar BD y variables (`kubectl describe job`) |
| Ejecución manual a la vez que la programada | `Forbid` no la cubre. Una de las dos puede fallar cerrada (ensayado), sin duplicados. No lanzar manuales mientras corre la programada |
| `registration-clock-regression` / `registration-time-regression` | Reloj del nodo o corte hacia atrás. Revisar la sincronización de hora; no reintentar en bucle |
| `registration-evidence-conflict` | Pertenencia incoherente. Escalar a Leon2411/PabloH126; no editar tablas a mano |

Los códigos `registration-*` no salen en el log del Job (falla cerrado sin
detalle). Se diagnostican con los dueños del servicio, como dice
[registro #41](registration.md).

## 8. Recursos y actualización serial (#94)

Requests y limits por pod según [#94](../../../docs/reports/resources.md): API y
PostgreSQL con 50m / 128Mi de request y 500m / 256Mi de limit. El initContainer
`migrate` y el CronJob usan los mismos valores que la API.

| Medida (local) | API Problems | BD Problems |
| --- | --- | --- |
| Memoria en reposo | 122,1 MiB | 18,7 MiB |
| CPU en reposo | ≈0 | ≈0 |
| Carga de #268 (PR #543): CPU media / máxima | 144m / 314m | — |
| Carga de #268: memoria máxima | 133–135 MiB | — |

Con carga la memoria de la API pasa el request de 128Mi (52 % del limit). Queda
como dato para Plataforma en #94; aquí no se cambian requests ni cuotas.

Actualizar **un servicio por vez** (`serviceOverrides.<servicio>.image.tag`) y no
empezar el siguiente hasta que el primero quede `Ready`. #94 ya considera la
envolvente de rollout con `maxSurge`. En el ensayo, Knowledge siguió listo durante
toda la actualización de Problems.

## 9. Registro de imágenes y pendientes externos

Llenar una fila por imagen realmente publicada o desplegada. Imágenes del ensayo
(solo locales, sin digest de registro porque no se publicaron):

| Imagen local | Origen | ID local | Build | Publicación | Pull | Despliegue |
| --- | --- | --- | --- | --- | --- | --- |
| `hc-problems:269-actual` | `515e267` + `gunicorn.conf.py` de #269 | `sha256:e6ecacb8f396…` | ✅ local | ❌ | ❌ | ❌ |
| `hc-problems:269-anterior` | `d43a577` (antes de `recurrence.0002`) | `sha256:bc6deadcc6dc…` | ✅ local | ❌ | ❌ | ❌ |

Para una imagen publicada: SHA del commit, digest de
`docker buildx imagetools inspect ghcr.io/help-chair/hc-problems:<sha>`, número
del job de Jenkins, resultado del pull en el nodo, fecha y responsable.

Pendientes que no dependen de Problems:

- Publicación de `hc-problems` en GHCR desde Jenkins y acceso de descarga del
  clúster (Plataforma, [política GHCR](../../../platform/deploy/GHCR-POLICY.md)).
- Repetir las secciones 3 a 7 en testing con Accesos real.
- Acuerdo de política, N, T y frecuencia de recurrencia con Incidencias (#38).
- Valorar `preStop` y los requests de memoria (Plataforma, #94).

## 10. Evidencia del ensayo (7 dic 2026)

Entorno: Colima 0.10.3 (4 CPU, 4 GB) con Docker Engine 29.5.2, PostgreSQL 16 por
servicio y los limits de #94 por contenedor (`--cpus 0.5 --memory 256m`).
Identidad sintética: JWKS local con llave RSA efímera y token de 4 horas. Datos
sintéticos de 25 filas. Ningún valor secreto aparece en la salida.

| Ensayo | Resultado |
| --- | --- |
| Imagen | UID 10001, sin `/app/.env` |
| Sin `SECRET_KEY`, `DATABASE_URL`, `ALLOWED_HOSTS` o con `sqlite://` | Sale con código 1 o 3 en 1–2 s; el log no muestra valores |
| Sin `JWKS_URL`, `JWT_ISSUER` o `EMPRESA_ID` | Sigue corriendo; petición autenticada → 503 `identidad_no_disponible` |
| `migrate` en BD vacía | 22 migraciones en 1,4 s; repetir → `No migrations to apply.` |
| `migrate --check` y `makemigrations --check --dry-run` | Código 0 |
| Arranque | `ready` 200 en 3,2 s; `live` 200 |
| Token válido / alterado / ID inexistente | 200 / 401 `no_autenticado` / 404 `no_encontrado` |
| Logs | 13 de 13 líneas en JSON y ninguna `ERROR` (antes de la corrección cada arranque traía un `ERROR` del socket) |
| BD detenida con tráfico | `live` 200, `ready` 503; las 25 peticiones fallidas dieron **500 en HTML** (hallazgo abajo) |
| BD de vuelta | `ready` 200 en 1,5 s, sin reiniciar la API |
| SIGTERM (`docker stop -t 35`) | 1,3 s, código 0, sin OOM; 40 peticiones con 200 y después conexión rechazada |
| Actualización 21 → 22 migraciones | `migrate` 2,1 s, `ready` en 5,1 s, datos 25 → 25, Knowledge siguió listo |
| Imagen anterior sobre esquema nuevo | `ready` 200 y lista 200 |
| `pg_restore` del respaldo previo | Código 0; 21 migraciones; datos 50 → 25 (lo escrito después se pierde) |
| Ingesta de 5 observaciones | 5 `accepted`; repetir → `duplicate-message`; sin `--verified-input` → rechazada |
| `run_recurrence` (N=3, T=7 días) | `created=1 linked=4 closed=0`; repetir → `created=0` |
| Dos `run_recurrence` a la vez sin trabajo nuevo | Uno termina con `created=0` y el otro falla cerrado (código 1) |
| Dos `run_recurrence` a la vez con un patrón nuevo (3 observaciones de otro servicio) | Uno da `created=1 linked=3` y el otro `created=0`; la siguiente ejecución da `created=0` |
| Problemas de origen `patron` al final | 2, uno por servicio, ambos `registrado`: sin duplicados |
| Sin `PATTERNS_THRESHOLD` / con BD caída | Código 1 sin detalles; la siguiente ejecución funciona |

**Hallazgo para los dueños de Problems:** con la BD caída, Problems responde
`500` en HTML (`Server Error (500)`) y el log registra `OperationalError`.
Knowledge responde 503 JSON `servicio_no_disponible`. El contrato de Problems solo
declara 503 para `identidad_no_disponible`, así que alinear código y contrato
queda para un issue aparte. Este PR no cambia la API ni el OpenAPI.

`make lint` y `make test` (1126 pruebas, cobertura 96,83 %) pasan con el cambio de
`gunicorn.conf.py`.

## English

Operations runbook for Problems (#269): required environment by name and format,
migrations, probes, sanitized JSON logs, SIGTERM shutdown, image change and
backup-based rollback, authorized recurrence scheduling, #94 resources and serial
updates. Build and rehearsals were verified locally on 7 Dec 2026; GHCR
publication, pull and cluster deployment are **not** verified. Gunicorn's control
socket is disabled because the `app` user has no writable `HOME`. Finding: with
the database down Problems returns an HTML 500, unlike Knowledge's JSON 503.
