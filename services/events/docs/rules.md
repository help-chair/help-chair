# Reglas de destino de Eventos / Event routing rules

*Español primero, English below.*

> Relacionado / Related: [`ARCHITECTURE.md`](../../../docs/ARCHITECTURE.md) (§6) · [`ITIL-MAPPING.md`](../../../docs/ITIL-MAPPING.md) · [`test_rules.py`](../tests/test_rules.py) · [Equivalencia de nombres / Name equivalence](#9-equivalencia-de-nombres-español--código-y-api)

---

## Español

### 1. Propósito y alcance

- El motor de **Eventos** recibe un evento y decide a dónde va.
- Práctica ITIL v4: **Monitoring and Event Management** (Gestión de Eventos).
- Estas reglas son la **especificación** del servicio (issue #67).
- Se verifican con pruebas **pytest parametrizadas** en `services/events/tests/test_rules.py` antes de implementar el motor (**TDD**).
- Las 9 reglas ya están implementadas y ninguna prueba queda marcada como `xfail`.
- Servicios existentes: Accesos, Eventos, Peticiones, Incidencias, Problemas y Base de Conocimiento (KB).

### 2. Reglas de destino

| # | Condición | Tipo | Destino | Descripción |
|---|---|---|---|---|
| 1 | Evento de sistema | Informativo | Solo registro | Un evento informativo no necesita gestión, solo queda como bitácora y se cierra solo, sin intervención. |
| 2 | Lo dispara un usuario y hay solución en la KB | Informativo | El autor de dicha solución | Es autoservicio con la base de conocimiento; se le entrega al usuario la solución ya redactada. Si la encuesta dice "no resolvió", el evento se redirige al autor de la solución. |
| 3 | Advertencia bajo el umbral de recurrencia | Advertencia | Eventos | Advertencia aislada o poco frecuente: se registra y suma a un contador. Al cruzar el umbral (N veces en T días), publica `event.threshold_reached` por el outbox; la regla 7 reevalúa y enruta el patrón a Problemas. |
| 4 | Seguridad o credenciales no informativas | Advertencia (eventos de seguridad de Accesos marcados como excepción conservan `EXCEPTION`) | Accesos / Seguridad | Se verifica directamente con Accesos, que valida la solicitud y toma la acción de seguridad pertinente. |
| 5 | Solicitud estándar del catálogo | Informativo | Peticiones | Requisito de un departamento ya contemplado en el catálogo de servicios. |
| 6 | Falla, degradación o interrupción | Excepción | Incidencias | Restauración del servicio ante una falla puntual, sin buscar todavía la causa de fondo. |
| 7 | Patrón repetido | Excepción | Problemas | Se registra cuántas veces se repitió el patrón para investigar la causa raíz y documentar posibles soluciones o un **Error conocido**. |
| 8 | Requiere modificar configuración o infraestructura | Informativo | Peticiones | Si hace falta cambiar equipo, configuración o instrumentación, Peticiones gestiona el cambio, ya que el MVP absorbe Change Enablement. |
| 9 | Ninguna de las anteriores coincide | Excepción | Incidencias | El evento no pudo encontrar una relación; pasa a Incidencias para que se revise y clasifique (**triage manual**). |

- La columna **Tipo** es la clasificación ITIL que **la regla asigna** al evento (Informativo, Advertencia o Excepción); no es una condición de entrada y puede diferir del tipo con el que llegó. Ejemplos: un evento de seguridad que llega como Excepción sale como Advertencia (regla 4); una advertencia que alcanza el umbral sale como Excepción (regla 7).
- Excepción específica de R4: los eventos contractuales `access.cuenta.bloqueada` y `access.password.cambiada` con `forzado=true` conservan `EXCEPTION` al enrutarse a Accesos. El resto de los eventos de seguridad mantiene la clasificación definida por R4. La detección literal de logins forzados o permisos indebidos queda pendiente de que Accesos los publique en el contrato.
- Los eventos informativos de seguridad (como los logins exitosos y los fallidos bajo el umbral) no pasan por R4, para conservar su clasificación informativa.
- Las reglas 1, 2 y 3 se resuelven dentro de Eventos o con la KB; las demás enrutan a otro servicio.
- En cada cruce ascendente del umbral de una advertencia, Eventos encola `event.threshold_reached` en la misma transacción del registro. No repite mientras el contador siga sobre el umbral; una nueva subida tras caer bajo el umbral es otro cruce.

### 3. Orden de evaluación

> Propuesta, por confirmar con el equipo.

**La primera regla que coincide gana.** Orden: `4 → 2 → 7 → 8 → 5 → 6 → 3 → 1 → 9`.

| Posición | Regla | Justificación |
|---|---|---|
| 1 | 4 | La seguridad no informativa siempre va primero, aunque haya solución en la KB o el evento se repita. |
| 2 | 2 | El autoservicio con KB va antes de abrir trabajo en otro servicio. |
| 3 | 7 | Los patrones repetidos van antes que fallas o advertencias individuales. |
| 4 | 8 | Un cambio de infraestructura es más específico que una solicitud estándar. |
| 5 | 5 | Solicitud explícita del catálogo. |
| 6 | 6 | Falla puntual, no repetida: restaurar el servicio. |
| 7 | 3 | Advertencia bajo el umbral: solo suma al contador. |
| 8 | 1 | Informativo de sistema sin acción: solo registro. |
| 9 | 9 | Red de seguridad; siempre al final. |

### 4. Entradas y salidas

**Entrada:** campos del evento.

| Campo | Tipo de dato | Valores |
|---|---|---|
| `origen` | texto | `sistema`, `usuario` |
| `tipo` | texto | `informativo`, `advertencia`, `excepcion` (tipo con el que llega el evento) |
| `requiere_accion` | bool | `true`, `false` |
| `categoria` | texto o vacío | `seguridad`, `solicitud_catalogo`, `falla`, `cambio`; vacío si no aplica |
| `autor_solucion_kb` | texto o vacío | autor del artículo de la KB que resuelve el evento |
| `repeticiones` | entero | veces que se repitió el patrón dentro de la ventana de T días |
| `umbral` | entero | N |

**Salida:** `Decision(regla, destino, tipo)`.

| Regla | Condición en campos | `destino` | `tipo` asignado |
|---|---|---|---|
| 1 | `origen = sistema`, `tipo = informativo`, `requiere_accion = false` | `registro` | `informativo` |
| 2 | `origen = usuario`, `autor_solucion_kb` no vacío | `autor_solucion` | `informativo` |
| 3 | `tipo = advertencia`, `repeticiones < umbral` | `eventos` | `advertencia` |
| 4 | `categoria = seguridad`, `tipo != informativo` | `accesos` | `advertencia` (salvo la excepción contractual de seguridad de Accesos) |
| 5 | `categoria = solicitud_catalogo` | `peticiones` | `informativo` |
| 6 | `categoria = falla` | `incidencias` | `excepcion` |
| 7 | `repeticiones >= umbral` | `problemas` | `excepcion` |
| 8 | `categoria = cambio` | `peticiones` | `informativo` |
| 9 | ninguna de las anteriores | `incidencias` | `excepcion` |

- Las condiciones se evalúan en el orden de la sección 3, no en orden numérico.
- `tipo` de la salida es la clasificación asignada por la regla (sección 2); el `tipo` de la entrada solo participa en las reglas 1 y 3.
- "Superar el umbral" se interpreta como `repeticiones >= umbral`.

### 5. Casos de borde y pruebas

| Caso | Regla esperada | Tipo asignado |
|---|---|---|
| Advertencia con `repeticiones = umbral - 1` | 3 | Advertencia |
| Advertencia con `repeticiones = umbral` | 7 | Excepción (reclasificada) |
| Falla repetida (`repeticiones >= umbral`) | 7 (no 6) | Excepción |
| Seguridad con solución en KB o repetida | 4 | Advertencia |
| Falla de usuario con solución en KB | 2 | Informativo |
| Informativo de usuario sin KB | 9 | Excepción |
| Evento de sistema informativo con `requiere_accion = true` | 9 | Excepción |
| Evento sin coincidencia | 9 | Excepción |

### 6. Triage manual de R9, asignación y SLA

Cuando R9 enruta un evento a Incidencias, el triage manual modifica el evento original en
Eventos mediante `PATCH /events/{id}` o `POST /events/{id}/transitions`. Ambas operaciones
requieren un JWT RS256 válido con el permiso `tickets:atender`. Para quedar en `ASSIGNED` el
evento debe tener un responsable (`assigned_to_ref`) o un grupo (`assigned_group_ref`).

Al asignar, Eventos busca primero una política SLA aplicable a la prioridad y al servicio.
Si no la encuentra, usa la prioridad global configurada en
`EVENTS_DEFAULT_ASSIGNMENT_SLA_PRIORITY` (por defecto `P3`) y la política global para esa
prioridad. Si tampoco existe una política global válida, la operación falla con `422` y se
revierte: no quedan cambios parciales, notificación ni mensaje en el outbox. Las políticas
globales P1–P4 las siembra `manage.py seed_defaults` (`make seed` y el initContainer de Helm),
así que un stack recién aprovisionado ya puede asignar.

Las fechas de respuesta y resolución se calculan sumando minutos corridos a `first_seen_at`,
no desde el momento del triage. Por eso pueden estar vencidas cuando se asigna un evento que
permaneció mucho tiempo pendiente. La API devuelve las fechas y la política SLA tanto al
asignar como al consultar el evento.

Cada transición a `ASSIGNED` y cada cambio de responsable mientras el evento sigue
`ASSIGNED` crea una notificación in-app para `reporter_ref`; si no hay reportante, se conserva
como registro de auditoría sin destinatario. El usuario autenticado solo consulta y marca
como leídas sus propias notificaciones.

El outbox emite el mensaje contractual existente `event.state_changed` cuando cambia el
estado. La sincronización ampliada de clasificación y responsable con el incidente remoto de
R9 requiere una futura extensión contractual y un consumidor de Incidencias; no se inventan
mensajes nuevos en esta implementación.

**Correr las pruebas:**

```bash
cd services/events
make test
```

- Dos pruebas guardia verifican que las 9 reglas tengan al menos un caso y que el tipo asignado de cada una coincida con la tabla de la sección 2.
- `tests/test_rules_e2e.py` prueba cada regla contra los servicios reales: `make test-e2e` con el stack levantado o la etapa «Integración y E2E» de Jenkins (ver el README del servicio). La prueba de la regla 2 solo corre si el stack tiene la regla activa (`USE_REAL_KB` y `KNOWLEDGE_URL` en Eventos) y recibe `USE_REAL_KB=true`, `KB_USER_JWT` y `KB_QUERY`; si no, se salta con su motivo.

### 7. Supuestos y decisiones abiertas

- El orden de evaluación (sección 3) está por confirmar con el equipo.
- La regla 7 se evalúa solo por `repeticiones >= umbral`, no por "causa raíz desconocida", para no mandar toda falla nueva a Problemas.
- La regla 7 no distingue el `tipo` de entrada: un informativo repetido también llegaría a Problemas y se reclasificaría como Excepción. Por confirmar si se excluye.
- La política de recurrencia que siembra `seed_defaults` usa la acción `CREATE_PROBLEM`, así que en un stack recién sembrado la regla 7 envía el patrón a Problemas. `WATCH_ALERT` solo vigila y alerta, y queda para las políticas que configure la empresa. La migración `0015` cambió a `CREATE_PROBLEM` la política que antes se sembraba con `WATCH_ALERT`, solo si nadie la había editado.
- El `tipo` de salida lo asigna la regla; el `tipo` de entrada solo se usa en las reglas 1 y 3.
- La encuesta de la regla 2 no se modela en el motor: el destino es `autor_solucion` tanto al entregar la solución como al responder "no resolvió".
- La alerta de regla 3 se publica como `event.threshold_reached`; los consumidores deduplican por el `id` del sobre.
- El motor recibe `repeticiones` ya calculadas; N y T son parámetros externos.
- La KB debe guardar el autor de cada artículo para llenar `autor_solucion_kb`.

### 8. Referencias

- [`ARCHITECTURE.md`](../../../docs/ARCHITECTURE.md): sección 6, flujo de Eventos.
- [`ITIL-MAPPING.md`](../../../docs/ITIL-MAPPING.md): mapeo de servicios a prácticas ITIL v4.
- [`test_rules.py`](../tests/test_rules.py): pruebas parametrizadas de las reglas.
- [Runbook de Eventos](runbook-events.md): cómo ajustar umbrales y diagnosticar en operación.

### 9. Equivalencia de nombres (español ↔ código y API)

Esta especificación usa nombres en español. El motor (`events/rules.py`) los nombra en inglés
pero conserva los valores en español, y la API y la base de datos usan otros valores en inglés.
La traducción entre el modelo y el motor está en `events/services/dispatch.py` (`to_rule_event`,
`EVENT_TYPE`, `CATEGORY`, `ROUTABLE` y `BROKER_ROUTED`).

**Campos de entrada y de salida**

| Esta especificación | Motor (`events/rules.py`) | API y base de datos |
|---|---|---|
| `origen` | `Event.origin` (`Origin`) | `origin` |
| `tipo` (entrada) | `Event.event_type` (`EventType`) | `event_type` al registrar |
| `requiere_accion` | `Event.requires_action` | `action_required` |
| `categoria` | `Event.category` (`Category`) | `category` |
| `autor_solucion_kb` | `Event.kb_solution_author` | `event_kb_response.author_ref` (lo da la KB, no se envía al registrar) |
| `repeticiones` | `Event.repetitions` | `occurrence_count`: todas las llegadas del evento abierto (ver la nota) |
| `umbral` (N) | `Event.threshold` | `recurrence_policy.threshold_count`, copiado en `event.recurrence_threshold`. Con `WATCH_ALERT` el motor recibe un umbral inalcanzable |
| ventana T | (no llega al motor) | `recurrence_policy.window_days`, copiado en `event.recurrence_window_days`. Lo usa la alerta de la regla 3 (`event.threshold_reached`) |
| — | `Event.easy_difficulty` | dificultad fácil del artículo (regla 2, prioridades de `KB_EASY_PRIORITIES`) |
| — | `Event.security_exception` | excepción contractual de seguridad de Accesos (regla 4) |
| `Decision(regla, destino, tipo)` | `Decision(rule, destination, event_type)` | `rule_code` (`R1`…`R9`) en `event_history` y `event_routing`; `event_type` final del evento |

> **Nota:** esta especificación cuenta `repeticiones` dentro de la ventana T, pero el motor
> recibe hoy `occurrence_count`, sin importar la antigüedad de cada llegada. La ventana T solo
> se aplica a la alerta de la regla 3, que cuenta las ocurrencias de los últimos T días con la
> misma huella, incluidas las de eventos ya cerrados.

**Valores**

| Campo | Esta especificación | Motor | API y base de datos |
|---|---|---|---|
| origen | `sistema` / `usuario` | `Origin.SYSTEM` / `Origin.USER` | `SYSTEM` / `USER` |
| tipo | `informativo` | `EventType.INFORMATIVE` | `INFORMATION` |
| tipo | `advertencia` | `EventType.WARNING` | `WARNING` |
| tipo | `excepcion` | `EventType.EXCEPTION` | `EXCEPTION` |
| categoría | `seguridad` | `Category.SECURITY` | `SECURITY` |
| categoría | `solicitud_catalogo` | `Category.CATALOG_REQUEST` | `REQUEST` |
| categoría | `falla` | `Category.FAILURE` | `FAILURE` |
| categoría | `cambio` | `Category.CHANGE` | `CHANGE` |
| categoría | vacío | `None` | `GENERAL` |

**Destinos**

| Regla | Esta especificación | Motor (`Destination`) | Qué queda en Eventos |
|---|---|---|---|
| 1 | `registro` | `LOG` | Sin envío: el evento se cierra con `closure_code = AUTO_LOGGED` |
| 2 | `autor_solucion` | `SOLUTION_AUTHOR` | Sin envío: `event_kb_response` y una entrada `R2` en el historial con destino `SOLUTION_AUTHOR` |
| 3 | `eventos` | `EVENT` | Sin envío: el evento sigue en Eventos y suma ocurrencias |
| 4 | `accesos` | `ACCESS` | Mensaje `events.routed.access` en el outbox (`ACCESS`) |
| 5 | `peticiones` | `REQUEST` | Mensaje `events.routed.requests` en el outbox (`REQUESTS`) |
| 6 | `incidencias` | `INCIDENT` | `event_routing` con `destination = INCIDENTS` |
| 7 | `problemas` | `PROBLEM` | `event_routing` con `destination = PROBLEMS` |
| 8 | `peticiones` | `CHANGE` (`cambios`) | Mensaje `events.routed.requests` en el outbox (`REQUESTS`); el consumidor lo crea como cambio |
| 9 | `incidencias` | `MANUAL_TRIAGE` (`triage_manual`) | `event_routing` con `destination = INCIDENTS` |

---

## English

### 1. Purpose and scope

- The **Events** engine receives an event and decides where it goes.
- ITIL v4 practice: **Monitoring and Event Management**.
- These rules are the service **specification** (issue #67).
- They are verified with **parametrized pytest** tests in `services/events/tests/test_rules.py` before the engine is implemented (**TDD**).
- All 9 rules are implemented and no test is marked `xfail`.
- Existing services: Access, Events, Requests, Incidents, Problems and Knowledge Base (KB).

### 2. Routing rules

| # | Condition | Type | Destination | Description |
|---|---|---|---|---|
| 1 | System event | Informational | Log only | An informational event needs no management; it is kept as a log entry and closes itself, with no intervention. |
| 2 | Triggered by a user and a KB solution exists | Informational | The author of that solution | Self-service through the knowledge base; the user receives the already written solution. If the survey says "not resolved", the event is redirected to the solution's author. |
| 3 | Warning below the recurrence threshold | Warning | Events | Isolated or infrequent warning: it is logged and added to a counter. On crossing the threshold (N times in T days), it publishes `event.threshold_reached` through the outbox; rule 7 re-evaluates and routes the pattern to Problems. |
| 4 | Non-informational security or credentials | Warning (contractual Access security exceptions retain `EXCEPTION`) | Access / Security | Verified directly with Access, which validates the request and takes the appropriate security action. |
| 5 | Standard catalog request | Informational | Requests | A department requirement already covered by the service catalog. |
| 6 | Failure, degradation or outage | Exception | Incidents | Service restoration after a one-off failure, without looking for the underlying cause yet. |
| 7 | Repeated pattern | Exception | Problems | The number of repetitions is recorded to investigate the root cause and document possible solutions or a **Known Error**. |
| 8 | Requires a configuration or infrastructure change | Informational | Requests | If equipment, configuration or instrumentation must change, Requests manages the change, since the MVP absorbs Change Enablement. |
| 9 | None of the above matches | Exception | Incidents | The event could not be matched; it goes to Incidents for review and classification (**manual triage**). |

- The **Type** column is the ITIL classification that **the rule assigns** to the event (Informational, Warning or Exception); it is not an input condition and may differ from the type the event arrived with. Examples: a security event arriving as Exception leaves as Warning (rule 4); a warning that reaches the threshold leaves as Exception (rule 7).
- R4 exception: contractual `access.cuenta.bloqueada` and `access.password.cambiada` messages with `forzado=true` retain `EXCEPTION` when routed to Access. Other security events keep R4's existing classification. Literal forced-login and improper-permission detection waits for Access to publish those event types in its contract.
- Informational security events (such as successful logins and failed logins below the threshold) do not pass through R4, preserving their informational classification.
- Rules 1, 2 and 3 are resolved inside Events or with the KB; the others route to another service.
- On each upward crossing of a warning threshold, Events enqueues `event.threshold_reached` in the same registration transaction. It does not repeat while the count remains above threshold; rising above it again after falling below is a new crossing.

### 3. Evaluation order

> Proposal, to be confirmed with the team.

**The first matching rule wins.** Order: `4 → 2 → 7 → 8 → 5 → 6 → 3 → 1 → 9`.

| Position | Rule | Rationale |
|---|---|---|
| 1 | 4 | Non-informational security always comes first, even if a KB solution exists or the event repeats. |
| 2 | 2 | KB self-service comes before opening work in another service. |
| 3 | 7 | Repeated patterns come before individual failures or warnings. |
| 4 | 8 | An infrastructure change is more specific than a standard request. |
| 5 | 5 | Explicit catalog request. |
| 6 | 6 | One-off, non-repeated failure: restore the service. |
| 7 | 3 | Warning below the threshold: only adds to the counter. |
| 8 | 1 | System informational event with no action: log only. |
| 9 | 9 | Safety net; always last. |

### 4. Inputs and outputs

**Input:** event fields.

| Field | Data type | Values |
|---|---|---|
| `origen` | text | `sistema`, `usuario` |
| `tipo` | text | `informativo`, `advertencia`, `excepcion` (type the event arrives with) |
| `requiere_accion` | bool | `true`, `false` |
| `categoria` | text or empty | `seguridad`, `solicitud_catalogo`, `falla`, `cambio`; empty if none applies |
| `autor_solucion_kb` | text or empty | author of the KB article that resolves the event |
| `repeticiones` | integer | times the pattern repeated within the T-day window |
| `umbral` | integer | N |

**Output:** `Decision(regla, destino, tipo)`.

| Rule | Field condition | `destino` | Assigned `tipo` |
|---|---|---|---|
| 1 | `origen = sistema`, `tipo = informativo`, `requiere_accion = false` | `registro` | `informativo` |
| 2 | `origen = usuario`, `autor_solucion_kb` not empty | `autor_solucion` | `informativo` |
| 3 | `tipo = advertencia`, `repeticiones < umbral` | `eventos` | `advertencia` |
| 4 | `categoria = seguridad`, `tipo != informativo` | `accesos` | `advertencia` (except contractual Access security exceptions) |
| 5 | `categoria = solicitud_catalogo` | `peticiones` | `informativo` |
| 6 | `categoria = falla` | `incidencias` | `excepcion` |
| 7 | `repeticiones >= umbral` | `problemas` | `excepcion` |
| 8 | `categoria = cambio` | `peticiones` | `informativo` |
| 9 | none of the above | `incidencias` | `excepcion` |

- Conditions are evaluated in the order of section 3, not in numeric order.
- The output `tipo` is the classification assigned by the rule (section 2); the input `tipo` only takes part in rules 1 and 3.
- "Exceeding the threshold" is read as `repeticiones >= umbral`.

### 5. Edge cases and tests

| Case | Expected rule | Assigned type |
|---|---|---|
| Warning with `repeticiones = umbral - 1` | 3 | Warning |
| Warning with `repeticiones = umbral` | 7 | Exception (reclassified) |
| Repeated failure (`repeticiones >= umbral`) | 7 (not 6) | Exception |
| Security with a KB solution or repeated | 4 | Warning |
| User failure with a KB solution | 2 | Informational |
| User informational event without KB | 9 | Exception |
| System informational event with `requiere_accion = true` | 9 | Exception |
| Event with no match | 9 | Exception |

### 6. Manual R9 triage, assignment and SLA

When R9 routes an event to Incidents, manual triage updates the original Events record through
`PATCH /events/{id}` or `POST /events/{id}/transitions`. Both operations require a valid RS256
JWT with the `tickets:atender` permission. An event can enter `ASSIGNED` only with an assignee
(`assigned_to_ref`) or group (`assigned_group_ref`).

On assignment, Events first looks for an SLA policy applicable to the priority and service.
If none applies, it uses the global priority configured by
`EVENTS_DEFAULT_ASSIGNMENT_SLA_PRIORITY` (default `P3`) and the global policy for that
priority. If no valid global policy exists either, the operation fails with `422` and rolls
back: no partial changes, notification, or outbox message are retained. The global P1–P4
policies are seeded by `manage.py seed_defaults` (`make seed` and the Helm initContainer), so a
newly provisioned stack can already assign events.

Response and resolution deadlines are calculated by adding calendar minutes to `first_seen_at`,
not from the time of triage. Therefore, a deadline may already have passed when an event has
remained pending for a long time. The API returns both deadlines and the SLA policy when
assigning and when retrieving the event.

Each transition to `ASSIGNED` and each assignee change while the event remains `ASSIGNED`
creates an in-app notification for `reporter_ref`; if there is no reporter, it is retained as
an audit record without a recipient. An authenticated user can only list and mark their own
notifications as read.

The outbox emits the existing contractual `event.state_changed` message when the state changes.
Extended synchronization of classification and assignee with the remote R9 incident requires
a future contract extension and an Incidents consumer; this implementation does not invent new
messages.

**Running the tests:**

```bash
cd services/events
make test
```

- Two guard tests check that all 9 rules have at least one case and that each rule's assigned type matches the table in section 2.
- `tests/test_rules_e2e.py` tests each rule against the real services: `make test-e2e` with the stack up, or the Jenkins «Integración y E2E» stage (see the service README). The rule 2 test only runs if the stack has the rule enabled (`USE_REAL_KB` and `KNOWLEDGE_URL` in Events) and it gets `USE_REAL_KB=true`, `KB_USER_JWT` and `KB_QUERY`; otherwise it is skipped with its reason.

### 7. Assumptions and open decisions

- The evaluation order (section 3) is still to be confirmed with the team.
- Rule 7 is evaluated only by `repeticiones >= umbral`, not by "unknown root cause", so that not every new failure goes to Problems.
- Rule 7 ignores the input `tipo`: a repeated informational event would also reach Problems and be reclassified as Exception. To be confirmed whether it should be excluded.
- The recurrence policy seeded by `seed_defaults` uses the `CREATE_PROBLEM` action, so on a freshly seeded stack rule 7 sends the pattern to Problems. `WATCH_ALERT` only watches and alerts, and is left for policies the company configures. Migration `0015` switched the policy previously seeded with `WATCH_ALERT` to `CREATE_PROBLEM`, only if nobody had edited it.
- The output `tipo` is assigned by the rule; the input `tipo` is only used by rules 1 and 3.
- The rule 2 survey is not modeled in the engine: the destination is `autor_solucion` both when delivering the solution and when the answer is "not resolved".
- The rule 3 alert is published as `event.threshold_reached`; consumers deduplicate by the envelope `id`.
- The engine receives `repeticiones` already computed; N and T are external parameters.
- The KB must store the author of each article to fill `autor_solucion_kb`.

### 8. References

- [`ARCHITECTURE.md`](../../../docs/ARCHITECTURE.md): section 6, Events flow.
- [`ITIL-MAPPING.md`](../../../docs/ITIL-MAPPING.md): mapping of services to ITIL v4 practices.
- [`test_rules.py`](../tests/test_rules.py): parametrized rule tests.
- [Events runbook](runbook-events.md): how to tune thresholds and troubleshoot in operation.

### 9. Name equivalence (Spanish ↔ code and API)

This specification uses Spanish names. The engine (`events/rules.py`) names them in English but
keeps Spanish values, and the API and database use other English values. The translation between
the model and the engine lives in `events/services/dispatch.py` (`to_rule_event`, `EVENT_TYPE`,
`CATEGORY`, `ROUTABLE` and `BROKER_ROUTED`).

**Input and output fields**

| This specification | Engine (`events/rules.py`) | API and database |
|---|---|---|
| `origen` | `Event.origin` (`Origin`) | `origin` |
| `tipo` (input) | `Event.event_type` (`EventType`) | `event_type` on registration |
| `requiere_accion` | `Event.requires_action` | `action_required` |
| `categoria` | `Event.category` (`Category`) | `category` |
| `autor_solucion_kb` | `Event.kb_solution_author` | `event_kb_response.author_ref` (comes from the KB, not sent on registration) |
| `repeticiones` | `Event.repetitions` | `occurrence_count`: every arrival of the open event (see the note) |
| `umbral` (N) | `Event.threshold` | `recurrence_policy.threshold_count`, copied to `event.recurrence_threshold`. With `WATCH_ALERT` the engine gets an unreachable threshold |
| window T | (does not reach the engine) | `recurrence_policy.window_days`, copied to `event.recurrence_window_days`. Used by the rule 3 alert (`event.threshold_reached`) |
| — | `Event.easy_difficulty` | easy article difficulty (rule 2, priorities in `KB_EASY_PRIORITIES`) |
| — | `Event.security_exception` | Access contractual security exception (rule 4) |
| `Decision(regla, destino, tipo)` | `Decision(rule, destination, event_type)` | `rule_code` (`R1`…`R9`) in `event_history` and `event_routing`; the event's final `event_type` |

> **Note:** this specification counts `repeticiones` within window T, but today the engine
> receives `occurrence_count`, regardless of how old each arrival is. Window T only applies to
> the rule 3 alert, which counts the occurrences with the same fingerprint in the last T days,
> including those of already closed events.

**Values**

| Field | This specification | Engine | API and database |
|---|---|---|---|
| origin | `sistema` / `usuario` | `Origin.SYSTEM` / `Origin.USER` | `SYSTEM` / `USER` |
| type | `informativo` | `EventType.INFORMATIVE` | `INFORMATION` |
| type | `advertencia` | `EventType.WARNING` | `WARNING` |
| type | `excepcion` | `EventType.EXCEPTION` | `EXCEPTION` |
| category | `seguridad` | `Category.SECURITY` | `SECURITY` |
| category | `solicitud_catalogo` | `Category.CATALOG_REQUEST` | `REQUEST` |
| category | `falla` | `Category.FAILURE` | `FAILURE` |
| category | `cambio` | `Category.CHANGE` | `CHANGE` |
| category | empty | `None` | `GENERAL` |

**Destinations**

| Rule | This specification | Engine (`Destination`) | What Events records |
|---|---|---|---|
| 1 | `registro` | `LOG` | No delivery: the event is closed with `closure_code = AUTO_LOGGED` |
| 2 | `autor_solucion` | `SOLUTION_AUTHOR` | No delivery: `event_kb_response` and an `R2` history entry with destination `SOLUTION_AUTHOR` |
| 3 | `eventos` | `EVENT` | No delivery: the event stays in Events and adds occurrences |
| 4 | `accesos` | `ACCESS` | `events.routed.access` message in the outbox (`ACCESS`) |
| 5 | `peticiones` | `REQUEST` | `events.routed.requests` message in the outbox (`REQUESTS`) |
| 6 | `incidencias` | `INCIDENT` | `event_routing` with `destination = INCIDENTS` |
| 7 | `problemas` | `PROBLEM` | `event_routing` with `destination = PROBLEMS` |
| 8 | `peticiones` | `CHANGE` (`cambios`) | `events.routed.requests` message in the outbox (`REQUESTS`); the consumer creates it as a change |
| 9 | `incidencias` | `MANUAL_TRIAGE` (`triage_manual`) | `event_routing` with `destination = INCIDENTS` |
