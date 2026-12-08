# Runbook de operación de Knowledge — #269

Procedimiento para operar Knowledge en un stack de empresa del chart
[`platform/deploy/helm/stack`](../../../platform/deploy/helm/stack/README.md).
Cada paso dice qué se **ensayó** y qué sigue **sin verificar**. La evidencia del
ensayo del 7 dic 2026 está al final. Problems tiene su propio
[runbook](../../problems/docs/operation-runbook.md) con la misma estructura;
la recurrencia solo existe allí.

Este documento no cambia manifiestos compartidos, permisos del clúster ni la
[política GHCR](../../../platform/deploy/GHCR-POLICY.md). Para desplegar, revertir y
respaldar se siguen los runbooks de Plataforma:
[despliegue en testing](../../../docs/runbooks/deploy-testing.md),
[rollback](../../../docs/runbooks/rollback.md),
[respaldos y restauración](../../../docs/runbooks/respaldos-restauracion.md) y
[falla de plataforma](../../../docs/runbooks/falla-plataforma.md).

En los comandos, `<namespace>` y `<release>` son los del stack (por ejemplo
`empresa-demo`). El Deployment es `knowledge`, su contenedor `app`, el
initContainer `migrate` y la base `knowledge-db` (StatefulSet).

## 1. Estado de verificación

| Paso | Estado al 7 dic 2026 |
| --- | --- |
| Build de la imagen | Verificado en local (Docker, Mac M1) desde `develop` `515e267` más el cambio de `gunicorn.conf.py` de #269 |
| Publicación en GHCR | **No verificada.** La API anónima de GHCR responde `403 DENIED` para `help-chair/hc-knowledge`; la publicación desde Jenkins está pendiente de Plataforma |
| Pull desde el clúster | **No verificado** |
| Despliegue en testing | **No verificado**; nada de este documento se ejecutó en Kubernetes |
| Ensayos de operación | Verificados en local con los límites de #94 y datos sintéticos (sección 9) |

## 2. Entorno obligatorio

Los valores nunca se escriben en values, manifiestos, argumentos, logs ni
evidencia. En el clúster llegan del ConfigMap `knowledge-config` y del Secret
externo `knowledge-secret`
([sección del chart](../../../platform/deploy/helm/stack/README.md#secret-externo-obligatorio-de-problems-y-knowledge)).

| Variable | Formato | Origen en el chart | Si falta (ensayado) |
| --- | --- | --- | --- |
| `SECRET_KEY` | Texto privado no vacío | Secret externo | No arranca: sale con código 1 o 3 en ~1 s, `Worker failed to boot` |
| `DATABASE_URL` | `postgres://usuario:contraseña@host:5432/bd`, con usuario y contraseña codificados como URI | Secret externo | No arranca. Una URL `sqlite://` también se rechaza |
| `ALLOWED_HOSTS` | Hosts separados por comas (el chart usa `*` porque el ingress filtra) | ConfigMap | No arranca |
| `JWKS_URL` | URL `http`/`https` del JWKS de Accesos | `services/knowledge.yaml` | No arranca |
| `JWT_ISSUER` | Issuer de los tokens de Accesos (`help-chair-access`) | `services/knowledge.yaml` | No arranca |
| `EMPRESA_ID` | Referencia de la empresa del stack | ConfigMap (`global.tenantId`) | No arranca |

A diferencia de Problems, Knowledge no arranca sin identidad completa. Opcionales
y formatos: [README](../README.md#configuración-del-proceso) y
[guía `.env`](dotenv.md).

`.env`: Django y gunicorn lo cargan solo si existe junto a `manage.py`, sin pisar
el entorno ya inyectado. `.dockerignore` lo excluye y las imágenes ensayadas no
contienen `/app/.env`. En el clúster no se usa.

## 3. Migraciones

El initContainer `migrate` corre `python manage.py migrate --noinput` antes de
que arranque `app`. Si falla, el pod nuevo no pasa de `Init` y el anterior sigue
atendiendo.

```bash
kubectl -n <namespace> logs deploy/knowledge -c migrate
kubectl -n <namespace> exec deploy/knowledge -c app -- python manage.py migrate --check
kubectl -n <namespace> exec deploy/knowledge -c app -- python manage.py showmigrations --plan
```

`migrate --check` sale con 0 cuando no queda nada pendiente y repetir `migrate`
es seguro. No migrar hacia atrás a mano (sección 6).

## 4. Salud, probes y logs

Probes del chart: startup `/health/live` (5 s × 30), liveness `/health/live`
(15 s × 3) y readiness `/health/ready` (10 s × 3), con timeout de 3 s.

- `live` solo comprueba el proceso: una caída de la BD **no** reinicia el pod.
- `ready` hace `SELECT 1` y da 503 con `"database": "down"` si la BD no responde.
- `ready` no comprueba tablas: ver sección 3.

```bash
kubectl -n <namespace> get pods -l app.kubernetes.io/name=knowledge
kubectl -n <namespace> logs deploy/knowledge -c app --since=15m
```

Los logs son JSON en stderr (`ts`, `level`, `logger`, `service`, `message`). El
access log solo trae método, estado y duración. Al compartir logs no pegar
entornos, DSN ni tokens.

**Corrección de #269:** `gunicorn.conf.py` pone `control_socket_disable = True`.
gunicorn 27 abría un socket de control en `$HOME/.gunicorn` y, como el usuario
`app` (UID 10001) no tiene `HOME` escribible, cada arranque registraba
`ERROR Control server error: [Errno 13] Permission denied`. El servicio no usa
ese socket.

## 5. Cierre con SIGTERM

gunicorn es el PID 1: con SIGTERM deja de aceptar conexiones, termina las
peticiones en curso y sale con 0. `GRACEFUL_TIMEOUT` es 30 s y el chart da
`terminationGracePeriodSeconds: 35`. Tras un reinicio,
`.status.containerStatuses[0].lastState` debe mostrar `exitCode` 0 y no
`OOMKilled`. El chart no tiene `preStop`; durante un rollout puede haber
peticiones rechazadas mientras el endpoint se actualiza.

## 6. Cambio de imagen y vuelta atrás

1. Confirmar que la imagen del SHA destino está publicada en GHCR (sección 8).
2. Ver si trae migraciones:
   `git diff --stat <sha_actual> <sha_nuevo> -- 'services/knowledge/*/migrations/*'`.
3. Si trae migraciones, sacar un respaldo `pg_dump -Fc` y comprobar que
   restaura, según [respaldos y restauración](../../../docs/runbooks/respaldos-restauracion.md)
   (`knowledge-db-backup`, PVC `knowledge-db-backups`, Secret `knowledge-secret`).
   Anotar la hora del respaldo.
4. Cambiar solo Knowledge con `serviceOverrides.knowledge.image.tag` y el
   `helm upgrade` del [runbook de despliegue](../../../docs/runbooks/deploy-testing.md).
   No actualizar Problems en el mismo paso.
5. Verificar: pod `Ready`, `migrate --check` en 0, lectura autenticada de
   `/api/knowledge/v1/articulos/` con 200 y logs sin `ERROR`.

Volver atrás:

- **Sin migraciones:** `helm rollback` según el [runbook de rollback](../../../docs/runbooks/rollback.md).
- **Con migraciones aditivas:** `helm rollback` de la imagen y dejar el esquema
  adelantado. Ensayado con `articles.0005_article_feedback`: la imagen anterior
  sobre el esquema nuevo responde `ready` 200 y lee y escribe artículos por ORM.
  Su lista HTTP da 403, igual que antes de actualizar, porque esa versión tenía
  otra matriz de permisos; no es efecto de la migración.
- **Si el esquema tiene que volver:** escalar con Leon2411/PabloH126, bajar
  `knowledge` a 0 réplicas, restaurar el respaldo y luego `helm rollback`.
  Ensayado: vuelve al esquema y a los datos del respaldo y **se pierde todo lo
  escrito después**.
- Migrar hacia atrás con `migrate articles <anterior>` **no está ensayado**.
- No hay rollback de datos sin respaldo verificado. No borrar PVC ni volúmenes.

## 7. Recursos y actualización serial (#94)

Requests y limits por pod según [#94](../../../docs/reports/resources.md): API y
PostgreSQL con 50m / 128Mi de request y 500m / 256Mi de limit; el initContainer
usa los mismos valores que la API.

| Medida (local) | API Knowledge | BD Knowledge |
| --- | --- | --- |
| Memoria en reposo | 124,2 MiB | 37,0 MiB |
| CPU en reposo | ≈0 | ≈0 |
| Carga de #268 (PR #543): CPU media / máxima | 157m / 457m (91 % del limit) | — |
| Carga de #268: memoria máxima | 133–135 MiB | — |

En reposo la API ya está cerca del request de 128Mi y con carga lo pasa. Queda
como dato para Plataforma en #94; aquí no se cambian requests ni cuotas.
Actualizar un servicio por vez y no empezar el siguiente hasta que el primero
quede `Ready`. En el ensayo, Problems siguió listo durante toda la actualización
de Knowledge.

## 8. Registro de imágenes y pendientes externos

Imágenes del ensayo (solo locales, sin digest de registro porque no se publicaron):

| Imagen local | Origen | ID local | Build | Publicación | Pull | Despliegue |
| --- | --- | --- | --- | --- | --- | --- |
| `hc-knowledge:269-actual` | `515e267` + `gunicorn.conf.py` de #269 | `sha256:928112877ed8…` | ✅ local | ❌ | ❌ | ❌ |
| `hc-knowledge:269-anterior` | `d932be3` (antes de `articles.0005`) | `sha256:a63b3d3bdd96…` | ✅ local | ❌ | ❌ | ❌ |

Para una imagen publicada registrar: SHA del commit, digest de
`docker buildx imagetools inspect ghcr.io/help-chair/hc-knowledge:<sha>`, número
del job de Jenkins, resultado del pull en el nodo, fecha y responsable.

Pendientes externos: publicación en GHCR y acceso de descarga (Plataforma),
repetir las secciones 3 a 6 en testing con Accesos real y valorar `preStop` y los
requests de memoria (Plataforma, #94).

## 9. Evidencia del ensayo (7 dic 2026)

Mismo entorno que el [ensayo de Problems](../../problems/docs/operation-runbook.md#10-evidencia-del-ensayo-7-dic-2026):
Colima con Docker Engine 29.5.2, PostgreSQL 16, limits de #94, identidad y datos
sintéticos.

| Ensayo | Resultado |
| --- | --- |
| Imagen | UID 10001, sin `/app/.env` |
| Sin cualquiera de las 6 variables o con `sqlite://` | No arranca: sale con código 1 o 3 en ~1 s; el log no muestra valores |
| `migrate` en BD vacía | 23 migraciones en 1,5 s; repetir → `No migrations to apply.` |
| `migrate --check` y `makemigrations --check --dry-run` | Código 0 |
| Arranque | `ready` 200 en 4,7 s; `live` 200 |
| Token válido / alterado / ID inexistente | 200 / 401 `no_autenticado` / 404 `no_encontrado` |
| Logs | 13 de 13 líneas en JSON y ninguna `ERROR` |
| BD detenida con tráfico | `live` 200, `ready` 503, peticiones con 503 JSON `servicio_no_disponible` |
| BD de vuelta | `ready` 200 en 0,5 s, sin reiniciar la API |
| SIGTERM (`docker stop -t 35`) | 1,4 s, código 0, sin OOM; 27 peticiones con 200 y después conexión rechazada |
| Actualización 22 → 23 migraciones | `migrate` 1,0 s, `ready` en 2,3 s, datos 25 → 25, Problems siguió listo |
| Imagen anterior sobre esquema nuevo | `ready` 200; lectura y escritura por ORM correctas; lista HTTP 403 por su matriz de permisos |
| `pg_restore` del respaldo previo | Código 0; 22 migraciones; datos 50 → 25 (lo escrito después se pierde) |

`make lint` y `make test` (743 pruebas, cobertura 95,25 %) pasan con el cambio de
`gunicorn.conf.py`.

## English

Operations runbook for Knowledge (#269): required environment, migrations,
probes, sanitized logs, SIGTERM, image change with backup-based rollback, #94
resources and serial updates. Build and rehearsals were verified locally on
7 Dec 2026; GHCR publication, pull and cluster deployment are **not** verified.
Unlike Problems, Knowledge refuses to start without its identity variables and
answers a JSON 503 when its database is down.
