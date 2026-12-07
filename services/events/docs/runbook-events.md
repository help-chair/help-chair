# Runbook del servicio de Eventos

[English summary ↓](#english-summary)

Guía para operar y diagnosticar Eventos sin conocer el código. Cada sección dice qué revisar, qué
hacer y cómo comprobar que funcionó. El detalle de diseño está en [`deduplication.md`](deduplication.md),
[`outbox.md`](outbox.md), [`rules.md`](rules.md) y el [modelo de datos](README.md).

## 0. Cómo ejecutar los comandos y quién puede hacerlo

Los comandos de este documento se escriben como `python manage.py <comando>`. Según el ambiente:

| Ambiente | Cómo se ejecuta `python manage.py <comando>` | Quién |
|---|---|---|
| Local sin contenedores | Desde `services/events`: `uv run python manage.py <comando>` | Cualquiera del equipo |
| Compose local | Desde la raíz: `podman compose -f platform/deploy/local/compose.yaml exec events python manage.py <comando>` (o `docker compose`) | Cualquiera del equipo |
| Testing y producción (Kubernetes) | `kubectl -n <namespace> exec deploy/events -c app -- python manage.py <comando>` | Solo Plataforma: el kubeconfig del equipo es de solo lectura (`get`, `describe` y `logs`), sin `exec` ni `port-forward` |

| Acción | Local | Testing y producción |
|---|---|---|
| Ver logs y estado de los pods | `make logs S=events` en la raíz | El equipo: `kubectl -n <namespace> logs deploy/events` (también `events-outbox` y `events-routing`) y `kubectl -n <namespace> get pods` |
| Usar la API (`/recurrence-policies`, `/sources`…) | `http://localhost:8001/api/events/v1` | Cualquiera con un JWT con el permiso requerido, por el gateway: `https://<host>/api/events/v1` |
| Abrir `/admin/` | `http://localhost:8001/admin/` con un superusuario (`python manage.py createsuperuser`) | No está expuesto: el ingress solo enruta `/api/events`. Lo abre Plataforma con `port-forward` |
| Ejecutar comandos de `manage.py` o el shell | Sí | Solo Plataforma (`kubectl exec`) |
| Cambiar variables de entorno | `.env` con `make run`. En el compose las variables están en `platform/deploy/local/compose.yaml`, que es de Plataforma | Se cambian en `platform/deploy/helm/stack/services/events.yaml` (archivo del equipo) con un PR; el pipeline de Plataforma redespliega |

Para la API se necesita un JWT de Accesos. Por ejemplo, con un administrador (permiso
`empresa:configurar`):

```bash
ACC=http://localhost:8002/api/access/v1        # en testing: https://<host>/api/access/v1
EV=http://localhost:8001/api/events/v1         # en testing: https://<host>/api/events/v1
TOKEN=$(curl -s -X POST "$ACC/login" -H 'Content-Type: application/json' \
  -d '{"correo":"<correo>","password":"<contraseña>"}' | sed -E 's/.*"acceso":"([^"]+)".*/\1/')
AUTH="Authorization: Bearer $TOKEN"
```

## 1. Dónde mirar primero

1. **Salud del servicio.** `GET /health/ready` responde `{"status": "ok", "database": "up",
   "outbox_pending": N}`, o `503` si la base no responde. En Kubernetes la usa la readiness
   probe: un pod que no queda `READY` en `kubectl get pods` no está respondiendo bien. La ruta
   `/health/` no pasa por el gateway.
2. **`outbox_pending`.** Mensajes que esperan salir al broker. Si crece sin parar, el publicador
   no está corriendo o el broker no responde: ver la [sección 2](#2-reintentar-el-outbox).
3. **Procesos.** Además de la API corren tres procesos:

   | Proceso | Compose local | Helm | Qué hace |
   |---|---|---|---|
   | `retry_routing --loop` | `events-worker` | `events-routing` | Entrega los envíos a Incidencias y Problemas y cierra las encuestas vencidas de la regla 2 |
   | `publish_outbox --loop` | `events-publisher` | `events-outbox` | Publica en NATS lo que quedó en `outbox_message` |
   | `consume_access_events` | `events-access-consumer` | `events-access-consumer` (apagado: `enabled: false`) | Convierte los mensajes de Accesos en eventos |

4. **Logs.** Son JSON, una línea por registro, con `level`, `service`, `correlation_id` y
   los campos propios de cada mensaje. Las claves útiles:

   | Clave del log | Qué significa | Sección |
   |---|---|---|
   | `outbox_broker_unavailable` | El broker no respondió; los mensajes siguen `PENDING` | [2](#2-reintentar-el-outbox) |
   | `outbox_publish_retry` | Un mensaje falló y se reintentará con espera | [2](#2-reintentar-el-outbox) |
   | `outbox_message_failed` | Un mensaje agotó `OUTBOX_MAX_ATTEMPTS` y quedó `FAILED` | [2](#2-reintentar-el-outbox) |
   | `outbox_published` | Pase del publicador con `count` mensajes publicados | — |
   | `event_routing_failed` | Un envío a otro servicio falló (`status` dice si queda `PENDING` o `TRIAGE`) | [3](#3-reintentar-los-envíos-a-otros-servicios) |
   | `event_routing_unexpected`, `event_dispatch_failed` | Error inesperado al enrutar; trae la traza | [3](#3-reintentar-los-envíos-a-otros-servicios) |
   | `event_registration_result` | Resultado del registro (`created`, `duplicate` o `auto_closed`) con `event_id` | [4](#4-diagnosticar-duplicados) |
   | `event_threshold_reached` | La regla 3 alcanzó el umbral | [5](#5-ajustar-umbrales) |
   | `kb_lookup_failed` | La Base de Conocimiento no respondió; el evento siguió la clasificación normal | — |

5. **Correlación.** Cada respuesta trae `X-Correlation-ID`. Con ese valor se encuentran todas
   las líneas de log de esa petición:
   `kubectl -n <namespace> logs deploy/events | grep <correlation-id>`.
6. **Resumen del estado** (cuántos mensajes y envíos hay en cada estado):

   ```bash
   python manage.py shell -c "from django.db.models import Count; from events.models import OutboxMessage, EventRouting; print('outbox:', dict(OutboxMessage.objects.order_by().values_list('status').annotate(n=Count('id')))); print('envios:', dict(EventRouting.objects.order_by().values_list('status').annotate(n=Count('id'))))"
   ```

## 2. Reintentar el outbox

El outbox guarda en `outbox_message` cada mensaje que Eventos publica en el broker
(`event.state_changed`, `event.routed` y `event.threshold_reached`) y el publicador lo envía
después. Los envíos de las reglas 4 (Accesos), 5 y 8 (Peticiones) también salen por aquí.

| Estado | Qué significa | Qué hacer |
|---|---|---|
| `PENDING` | Espera su turno o un reintento (`next_attempt_at`) | Nada, salvo que no avance: revisar el publicador y el broker |
| `PUBLISHED` | Ya salió | Nada |
| `FAILED` | Falló `OUTBOX_MAX_ATTEMPTS` veces (10 por defecto) por un error del propio mensaje | Corregir la causa y reencolar |

**Si `outbox_pending` crece:**

1. Revisa que el publicador corra (`events-publisher` o `events-outbox`) y lee su log.
2. Con `outbox_broker_unavailable`, el broker (NATS) no responde. Una caída **nunca** marca
   mensajes como `FAILED`: en cuanto el broker vuelve, el publicador los envía en orden. No hay
   que hacer nada en Eventos; se revisa el broker con Plataforma.
3. Si el publicador no corre, se puede forzar un pase que publica lo pendiente y termina:
   `python manage.py publish_outbox`.

**Si hay mensajes `FAILED`:**

1. Revisa la causa (`last_error`):

   ```bash
   python manage.py shell -c "from events.models import OutboxMessage, OutboxStatus; [print(m.id, m.subject, m.attempts, m.last_error[:150]) for m in OutboxMessage.objects.filter(status=OutboxStatus.FAILED).order_by('created_at')[:20]]"
   ```

   Causas típicas: un mensaje mayor al máximo del broker o un subject que el stream no acepta.
   Si no se corrige la causa, el mensaje vuelve a fallar.
2. Reencola. En `/admin/` → *Outbox messages*, filtra por `FAILED`, selecciona y usa la
   acción **Reintentar (volver a PENDING)**. Sin acceso al admin, con el shell:

   ```bash
   python manage.py shell -c "from django.utils import timezone; from events.models import OutboxMessage, OutboxStatus; print(OutboxMessage.objects.filter(status=OutboxStatus.FAILED).update(status=OutboxStatus.PENDING, attempts=0, next_attempt_at=timezone.now()))"
   ```

3. **Comprueba:** el resumen de la sección 1 ya no muestra `FAILED`, y el log del publicador
   trae `outbox_published` con `count` mayor que cero.

Reenviar es seguro: el `id` del mensaje viaja como `Nats-Msg-Id` (o `Idempotency-Key` en el plan
REST), JetStream descarta los repetidos y los consumidores deduplican por ese `id`.

## 3. Reintentar los envíos a otros servicios

Las reglas 6, 7 y 9 envían el evento por HTTP a Incidencias o Problemas. Cada envío es una fila
de `event_routing`; no pasa por el outbox.

| Estado | Qué significa |
|---|---|
| `PENDING` | Por entregar o reintentando. El worker lo intenta cada `ROUTING_RETRY_DELAY` segundos |
| `SENT` | Entregado; `remote_id` es el ID que devolvió el destino |
| `TRIAGE` | Se rindió: error no recuperable (por ejemplo un `4xx` del destino) o `ROUTING_MAX_ATTEMPTS` intentos (5 por defecto). Necesita una persona |

1. **Busca los envíos detenidos** (también se ven en `GET $EV/events/{id}/history`, con entradas
   `ROUTING`):

   ```bash
   python manage.py shell -c "from events.models import EventRouting, RoutingStatus; [print(r.event_id, r.destination, r.rule_code, r.attempts, r.last_error[:150]) for r in EventRouting.objects.filter(status=RoutingStatus.TRIAGE).order_by('id')[:20]]"
   ```

2. **Corrige la causa.** Las más comunes:

   | `last_error` | Causa | Dónde se corrige |
   |---|---|---|
   | Conexión rechazada o tiempo agotado | El destino está caído o la URL es incorrecta | `INCIDENTS_URL` / `PROBLEMS_URL` |
   | `401` o error al iniciar sesión | La cuenta de servicio no existe o su contraseña cambió | `SERVICE_ACCOUNT_EMAIL` / `SERVICE_ACCOUNT_PASSWORD` (o `SERVICE_JWT`), y Accesos |
   | `400` o `422` | El destino rechaza el cuerpo: diferencia de contrato | Coordinar con el equipo dueño del destino |

3. **Reencola** todos los `TRIAGE` (vuelven a `PENDING` con los intentos en cero):

   ```bash
   python manage.py retry_routing --requeue-triage
   ```

   Solo los de un destino (`INCIDENTS` o `PROBLEMS`):

   ```bash
   python manage.py shell -c "from events.services.dispatch import requeue_triage; print(requeue_triage('PROBLEMS'))"
   ```

4. **Entrega.** El worker los toma solo. Si no corre, un pase manual: `python manage.py retry_routing`.
5. **Comprueba:** el resumen de la sección 1 muestra los envíos como `SENT` y el historial del
   evento tiene «entregado a … (ID remoto …)».

- No se reintentan los envíos de eventos ya cerrados, rechazados o cancelados.
- Reintentar es seguro: cada envío lleva `Idempotency-Key` con el `id` del evento, así que el
  destino no crea un duplicado si el primer intento sí llegó.

## 4. Diagnosticar duplicados

Eventos junta en un solo evento las llegadas con la misma **huella**: tipo, origen, fuente,
servicio, y título y mensaje normalizados. La normalización reemplaza datos volátiles (UUID,
fechas, IP, hexadecimales, cantidades con unidad y números de 5 o más dígitos), pero conserva los
números cortos (`status 500` ≠ `status 404`). Detalle en [`deduplication.md`](deduplication.md).
Mientras el evento esté abierto, cada llegada nueva con su huella suma una ocurrencia y responde
`200`; la primera responde `201`.

**Herramientas:**

- `GET $EV/events/{id}`: `occurrence_count`, `first_seen_at` y `last_seen_at`.
- `GET $EV/events/{id}/history`: las fusiones por similitud aparecen con `actor_ref = dedup`.
- Ocurrencias de un evento, con cómo se fusionó cada una (`NEW`, `EXACT` o `FUZZY`) y su puntaje:

  ```bash
  python manage.py shell -c "from events.models import EventOccurrence; [print(o.occurred_at, o.match_kind, o.similarity, o.source, o.ingestion_key) for o in EventOccurrence.objects.filter(event_id='<id>').order_by('-occurred_at')[:20]]"
  ```

### Llegaron dos eventos que debían ser uno

1. Compara los dos eventos:

   ```bash
   python manage.py shell -c "from events.models import Event; [print(e.id, e.state, e.fingerprint[:12], e.event_type, e.origin, e.source_id, e.service_id, e.title) for e in Event.objects.filter(id__in=['<id-1>', '<id-2>'])]"
   ```

2. Según lo que cambie:

   | Diferencia | Por qué | Qué hacer |
   |---|---|---|
   | `state`: el primero ya estaba cerrado, rechazado o cancelado | Un evento terminado no absorbe llegadas nuevas | Es lo esperado |
   | `event_type`, `origin`, `source_id` o `service_id` | Forman parte de la huella | La fuente debe enviar siempre los mismos valores |
   | Solo el texto | La normalización no los iguala | Ver el paso 3 |

3. Mira el texto normalizado de cada uno:

   ```bash
   python manage.py shell -c "from events.services.fingerprint import normalize_text; print(normalize_text('<texto 1>')); print(normalize_text('<texto 2>'))"
   ```

   - Si difiere un número corto, es a propósito. `EVENT_MASK_SHORT_NUMBERS=true` también los
     enmascara, pero fusiona más y con más riesgo.
   - Si es una errata o una palabra distinta, activa la similitud ([sección 6](#6-activar-la-similitud)).

### Un evento juntó problemas distintos

1. Revisa sus ocurrencias (comando de arriba).
2. Si las que sobran son `FUZZY`, la similitud fusionó de más: sube `EVENT_FUZZY_THRESHOLD` o
   `EVENT_FUZZY_TOKEN_THRESHOLD`, o apágala.
3. Si son `EXACT`, la diferencia estaba en un dato que la normalización enmascara (por ejemplo
   un número de 5 dígitos o más). La fuente debe distinguir los casos en el título o en el
   mensaje con texto, no solo con ese dato.

Una fusión no se deshace: se puede cerrar el evento y las llegadas siguientes crean uno nuevo.

### La misma llegada contó dos veces

Pasa cuando la fuente reintenta un `POST` que sí llegó. Si la fuente manda `ingestion_key`, el
reintento devuelve el mismo evento sin sumar otra ocurrencia. Sin esa clave cada reintento cuenta.
La clave solo se reconoce mientras su ocurrencia siga guardada (retención de
`EVENT_OCCURRENCE_RETENTION_DAYS`) o sea la última del evento.

## 5. Ajustar umbrales

El umbral N y la ventana T de las reglas 3 y 7 salen de `recurrence_policy`. Gana la política
activa más específica (tipo, categoría y servicio). Sin política aplicable, valen
`EVENT_THRESHOLD_DEFAULT` y `EVENT_WINDOW_DAYS_DEFAULT` con acción `CREATE_PROBLEM`.
`seed_defaults` siembra la de `WARNING`: 3 en 7 días, `CREATE_PROBLEM`.

| Valor | Para qué sirve hoy |
|---|---|
| `threshold_count` (N) | Regla 3: alerta y `event.threshold_reached`. Regla 7: envío a Problemas cuando `occurrence_count ≥ N` |
| `window_days` (T) | Solo la alerta de la regla 3: cuenta las ocurrencias con la misma huella de los últimos T días, incluidas las de eventos ya cerrados |
| `action` | `CREATE_PROBLEM`: la regla 7 envía a Problemas. `WATCH_ALERT`: solo alerta, nunca envía |

> **Ojo:** la regla 7 compara el total de llegadas del evento abierto (`occurrence_count`), no
> las de la ventana T. Tres advertencias iguales separadas por una semana llegan a Problemas con
> la política sembrada, aunque la alerta de la regla 3 no se dispare.

**Cambiar una política por la API** (JWT con `empresa:configurar`; ver la sección 0):

```bash
curl -s "$EV/recurrence-policies" -H "$AUTH"                                  # ver las políticas y su id
curl -s -X PATCH "$EV/recurrence-policies/<id>" -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"threshold_count": 5, "window_days": 3}'                              # cambiar N y T
curl -s -X PATCH "$EV/recurrence-policies/<id>" -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"action": "WATCH_ALERT"}'                                             # solo alertar
curl -s -X POST "$EV/recurrence-policies" -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"event_type": "WARNING", "category": "FAILURE", "service_code": "<código>", "threshold_count": 2, "window_days": 1, "action": "CREATE_PROBLEM"}'   # política más específica
```

- `event_type` o `category` en `null` (u omitidos) significan «cualquiera». `service_code` es el
  código del servicio en `/services`.
- `409`: ya existe una política con el mismo alcance; edítala en lugar de crear otra.
- `422` en `window_days`: la ventana supera la retención de ocurrencias.
- `PATCH` con `{"is_active": false}` la desactiva; `DELETE` la borra.
- En local también se editan en `/admin/` → *Recurrence policys*.

**Qué eventos toman el cambio.** Cada evento guarda una copia de la política al nacer
(`recurrence_threshold`, `recurrence_window_days` y `recurrence_action`). El cambio aplica a los
eventos nuevos; los que ya están abiertos conservan el umbral con el que nacieron.

**Ventana más larga que la retención.** Primero sube `EVENT_OCCURRENCE_RETENTION_DAYS`,
redespliega y ejecuta `python manage.py set_occurrence_retention` (solo PostgreSQL); después
cambia la política.

**Variables por defecto.** `EVENT_THRESHOLD_DEFAULT` y `EVENT_WINDOW_DAYS_DEFAULT` solo aplican
donde no hay política. Cambiarlas no modifica la política sembrada; para regresarla a esos
valores: `python manage.py seed_defaults --reset` (también restablece la matriz, los
modificadores y los SLA sembrados).

**Otros umbrales:**

| Umbral | Dónde |
|---|---|
| Logins fallidos de Accesos que forman un evento | `LOGIN_FAILED_THRESHOLD` (5) en `LOGIN_FAILED_WINDOW_SECONDS` (300) |
| Prioridad que sube por recurrencia | Modificador `recurrencia-10` (`OCCURRENCE_COUNT ≥ 10`, +1 nivel), en `/admin/` → *Priority modifiers* |

**Comprueba:** `GET $EV/recurrence-policies` muestra el valor nuevo, y el siguiente evento nuevo
lo trae copiado. Cuando un evento cruza el umbral de la regla 3, su historial tiene la entrada
`R3` y el log `event_threshold_reached`.

## 6. Activar la similitud

La etapa 2 de la deduplicación junta en el evento abierto las llegadas casi idénticas (una
errata o una palabra distinta) que la huella exacta no iguala. Está **apagada** por defecto.

Solo fusiona cuando se cumplen todas estas condiciones:
- mismo tipo, origen, categoría, fuente y servicio, con un evento abierto visto dentro de la
  ventana T;
- tipos de `EVENT_FUZZY_TYPES` (`WARNING` e `INFORMATION`) y nunca categoría `SECURITY`;
- el mismo número de palabras, con una sola distinta y sin dígitos;
- Jaro-Winkler de esa palabra ≥ `EVENT_FUZZY_TOKEN_THRESHOLD` (0.88) y del texto completo ≥
  `EVENT_FUZZY_THRESHOLD` (0.95).

**Activarla:**

| Ambiente | Cómo |
|---|---|
| Local sin contenedores | `EVENT_FUZZY_ENABLED=true` en `.env` y reinicia `make run` |
| Compose local | Las variables de `events` están en `platform/deploy/local/compose.yaml` (de Plataforma); para probar, usa `make run` |
| Testing y producción | Cambia `EVENT_FUZZY_ENABLED: "false"` a `"true"` en `env:` de `platform/deploy/helm/stack/services/events.yaml`, abre el PR y Plataforma redespliega |

Los umbrales se ajustan con las mismas variables (`EVENT_FUZZY_THRESHOLD`,
`EVENT_FUZZY_TOKEN_THRESHOLD`, `EVENT_FUZZY_MAX_DIFF_TOKENS`, `EVENT_FUZZY_MIN_LENGTH`,
`EVENT_FUZZY_MAX_CANDIDATES` y `EVENT_FUZZY_TYPES`); sus valores y efectos están en
[`deduplication.md`](deduplication.md#5-configuración).

**Comprueba:** registra dos advertencias que solo difieran en una errata:

```bash
for m in "Retraso de replicación alto en el nodo primario de la base" \
         "Retraso de replicación alto en el nodo primaro de la base"; do
  curl -s -X POST "$EV/events" -H 'Content-Type: application/json' \
    -d "{\"origin\": \"SYSTEM\", \"event_type\": \"WARNING\", \"title\": \"Retraso de replicación\", \"message\": \"$m\"}"
  echo
done
```

- Activada: la segunda responde `200` con el mismo `id` y `occurrence_count: 2`. Su ocurrencia
  queda como `FUZZY` con su puntaje, y el historial tiene una entrada con `actor_ref = dedup`.
- Apagada: la segunda responde `201` con otro `id`.

**Apagarla:** el mismo cambio con `"false"`. Lo que ya se fusionó sigue fusionado.

---

## English summary

Operations runbook for the Events service. Commands are written as `python manage.py <command>`:
run them with `uv run` locally, with `podman compose … exec events` in the local compose, or
with `kubectl exec deploy/events -c app` in Kubernetes (Platform only; the team's kubeconfig is
read-only and `/admin/` is not exposed by the ingress).

1. **Where to look first:** `/health/ready` (`database`, `outbox_pending`), the three workers
   (`retry_routing`, `publish_outbox`, `consume_access_events`), JSON logs by key
   (`outbox_*`, `event_routing_failed`, `event_registration_result`, `event_threshold_reached`,
   `kb_lookup_failed`) and `X-Correlation-ID`.
2. **Retry the outbox:** a broker outage never marks messages `FAILED`; they leave once the broker
   is back. `FAILED` means `OUTBOX_MAX_ATTEMPTS` message errors: fix the cause, then requeue with
   the admin action *Reintentar (volver a PENDING)* or the shell one-liner. Republishing is safe
   (`Nats-Msg-Id`).
3. **Retry deliveries** to Incidents and Problems (`event_routing`): `TRIAGE` needs a person. Fix
   the URL, service account or contract issue, then run `retry_routing --requeue-triage`.
   Deliveries carry `Idempotency-Key`.
4. **Diagnose duplicates:** compare fingerprint inputs (type, origin, source, service, normalized
   text), check occurrences (`NEW`, `EXACT`, `FUZZY`) and use `ingestion_key` for source retries.
5. **Tune thresholds:** use `/recurrence-policies` (`empresa:configurar`). Each event keeps a copy
   of its policy, so changes apply to new events. Rule 7 compares the open event's total
   `occurrence_count` with N; window T only applies to the rule 3 alert.
6. **Enable similarity:** set `EVENT_FUZZY_ENABLED=true` in `.env` (local) or in the Helm values
   (`services/events.yaml`) and redeploy. Check it with two warnings that differ by one typo.
