# UAT de Eventos

## Alcance y preparación

Este guion valida las reglas R1–R9, deduplicación, recurrencia, ciclo de vida,
prioridad/SLA y permisos de `services/events`. Las rutas y esquemas usados aquí corresponden
a `contracts/events/openapi.yaml`.

La ejecución externa sigue pendiente: no se registran resultados como aprobados sin que una
persona ajena al equipo ejecute los casos en un entorno disponible. Al terminar, completar la
ficha de cada caso y la tabla de registro al final del documento. Los defectos observados se
abren como issues independientes y se enlazan desde la fila correspondiente.

### Requisitos previos

1. Usar una base de datos de demo o testing, nunca producción.
2. Desde `services/events`, preparar el servicio y datos:

   ```bash
   uv run python manage.py migrate --noinput
   uv run python manage.py seed_demo --reset
   uv run python manage.py runserver 127.0.0.1:8001
   ```

3. En otra terminal, definir:

   ```bash
   export BASE_URL=http://127.0.0.1:8001/api/v1
   export TOKEN_AGENT='<JWT válido con tickets:atender>'
   export TOKEN_USER='<JWT válido de usuario final>'
   export RUN_ID='uat-2026-12-03-01'
   ```

   Ejecutar los ejemplos desde Bash/Git Bash. `TOKEN_USER` debe pertenecer a un usuario final.
   Para R2, Eventos debe tener habilitada la integración con una KB de testing y esta debe
   contener una solución publicada que coincida con el título usado en el caso. `seed_demo`
   usa una KB local sintética únicamente para sus propios datos; no crea artículos en la KB
   externa.
4. Conservar los JSON de respuesta y, cuando se solicite, los resultados de `GET` de detalle,
   transiciones e historial como evidencia. En las peticiones repetidas de R3/R7 y deduplicación,
   conservar el mismo título, mensaje, servicio, fuente, origen y categoría; solo cambiar
   `ingestion_key`.
5. Si un caso se repite en la misma base, genera un `RUN_ID` nuevo. Para R2, prepara también
   una solución KB que pueda encontrarse con el título exacto.

Cada `curl` crea la petición; capturar su código HTTP y cuerpo. En todos los casos, usar:

```bash
curl --silent --show-error --include
```

Plantilla para ejecutar una creación (sustituir `<JSON del caso>` por el bloque del caso y
reemplazar `RUN_ID` por el valor configurado):

```bash
curl --silent --show-error --include \
  --request POST "$BASE_URL/events" \
  --header 'Content-Type: application/json' \
  --data-binary '<JSON del caso>'
```

Para GET, usar `curl --silent --show-error --include "$BASE_URL/events/$EVENT_ID"` y agregar
`/history` o `/transitions` según el caso. Las operaciones de gestión se envían con
`--header "Authorization: Bearer $TOKEN_AGENT"`.

Los IDs de evento se toman del campo `id` de la respuesta y se reutilizan como `$EVENT_ID`.

## Casos

### UAT-01 — R1: informativo de sistema se cierra automáticamente

- **Objetivo:** comprobar que un evento informativo sin acción termina en registro y se cierra.
- **Precondiciones:** demo sembrada; no existe un evento previo con este `RUN_ID`.
- **Entrada:**

  ```json
  {
    "origin": "SYSTEM",
    "event_type": "INFORMATION",
    "title": "UAT RUN_ID heartbeat",
    "message": "UAT RUN_ID comprobación de salud completada.",
    "service_code": "demo-platform-core",
    "source_name": "Demo Events Seed - Platform",
    "action_required": false
  }
  ```

- **Método/ruta:** `POST $BASE_URL/events`; luego `GET $BASE_URL/events/$EVENT_ID/history`.
- **HTTP esperado:** `201` en el registro; `200` al consultar historial.
- **Resultado esperado:** estado `CLOSED`, `closure_code=AUTO_LOGGED` y entrada `rule_code=R1`.
- **Evidencia:** respuestas de registro e historial.
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

### UAT-02 — R2: usuario recibe una solución de KB

- **Objetivo:** validar búsqueda de solución, respuesta automática y encuesta pendiente.
- **Precondiciones:** artículo publicado de KB de testing que coincida con `VPN no conecta`; KB
  habilitada; token de usuario final válido; ejecución en base limpia o tras `--reset`.
- **Entrada:**

  ```json
  {
    "origin": "USER",
    "event_type": "EXCEPTION",
    "title": "VPN no conecta",
    "message": "UAT RUN_ID: la conexión VPN falla al iniciar.",
    "service_code": "demo-collaboration",
    "source_name": "Demo Events Seed - User",
    "impact": "MEDIUM",
    "urgency": "MEDIUM"
  }
  ```

- **Método/ruta:** `POST $BASE_URL/events` con `Authorization: Bearer $TOKEN_USER`; luego
  `GET $BASE_URL/events/$EVENT_ID`.
- **HTTP esperado:** `201` y `200`.
- **Resultado esperado:** el detalle incluye `kb_response` en estado pendiente de encuesta y
  referencia al autor del artículo; historial incluye R2. Sin artículo coincidente, el caso no
  pasa y debe registrarse como defecto o bloqueo de entorno según la evidencia.
- **Evidencia:** cuerpo de detalle e historial y referencia del artículo publicado (sin incluir
  tokens ni datos sensibles).
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

### UAT-03 — R3: warning permanece bajo el umbral

- **Objetivo:** verificar que la primera y segunda ocurrencia no enrutan a Problemas.
- **Precondiciones:** política `WARNING/GENERAL` de `demo-platform-core`: `3` ocurrencias en
  `7` días; `RUN_ID` único.
- **Entrada base:**

  ```json
  {
    "origin": "SYSTEM",
    "event_type": "WARNING",
    "category": "GENERAL",
    "title": "UAT RUN_ID disco elevado",
    "message": "UAT RUN_ID uso de disco por encima del nivel habitual.",
    "service_code": "demo-platform-core",
    "source_name": "Demo Events Seed - Platform",
    "impact": "HIGH",
    "urgency": "HIGH"
  }
  ```

- **Método/ruta:** dos `POST $BASE_URL/events`, primero con `ingestion_key=RUN_ID-r3-1`,
  después con `ingestion_key=RUN_ID-r3-2`; luego `GET $BASE_URL/events/$EVENT_ID`.
- **HTTP esperado:** `201`, luego `200`, detalle `200`.
- **Resultado esperado:** mismo `id`, `occurrence_count=2` y sin entrada de routing a `PROBLEMS`.
  Este evento comparte huella con UAT-04.
- **Evidencia:** las dos respuestas y el detalle.
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

### UAT-04 — R7: al alcanzar N se alerta y enruta a Problemas

- **Objetivo:** verificar el cruce 2→3 y el destino R7 usando las ocurrencias de UAT-03.
- **Precondiciones:** UAT-03 aprobado; no cambiar ningún campo que forme parte de la huella.
- **Entrada:** repetir el JSON de UAT-03 con `ingestion_key=RUN_ID-r3-3`.
- **Método/ruta:** `POST $BASE_URL/events`, luego `GET $BASE_URL/events/$EVENT_ID`.
- **HTTP esperado:** `200` en ambos.
- **Resultado esperado:** `occurrence_count=3`; `routing` contiene `rule_code=R7` y
  `destination=PROBLEMS`. El estado puede permanecer `NEW` mientras el envío esté pendiente.
- **Evidencia:** respuesta del POST, detalle y entrada `event.threshold_reached` visible en la
  outbox/observabilidad del entorno.
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

### UAT-05 — El umbral solo alerta una vez mientras permanece superado

- **Objetivo:** comprobar que una cuarta ocurrencia no emite una segunda alerta del mismo cruce.
- **Precondiciones:** UAT-04 aprobado.
- **Entrada:** repetir el JSON de UAT-03 con `ingestion_key=RUN_ID-r3-4`.
- **Método/ruta:** `POST $BASE_URL/events`; consultar `GET $BASE_URL/events/$EVENT_ID`.
- **HTTP esperado:** `200` en ambas rutas.
- **Resultado esperado:** contador `4`, misma huella y un único mensaje de cruce de umbral para
  el evento. El número de ocurrencias por sí solo no debe generar alertas repetidas.
- **Evidencia:** respuesta, detalle y recuento de mensajes `event.threshold_reached` en la
  outbox/observabilidad.
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

### UAT-06 — R4: seguridad no informativa se clasifica como R4

- **Objetivo:** verificar la precedencia de seguridad sobre reglas posteriores.
- **Precondiciones:** demo sembrada.
- **Entrada:**

  ```json
  {
    "origin": "SYSTEM",
    "event_type": "EXCEPTION",
    "category": "SECURITY",
    "title": "UAT RUN_ID acceso sospechoso",
    "message": "UAT RUN_ID intento de acceso de prueba.",
    "service_code": "demo-platform-core",
    "source_name": "Demo Events Seed - Platform"
  }
  ```

- **Método/ruta:** `POST $BASE_URL/events`; luego `GET $BASE_URL/events/$EVENT_ID/history`.
- **HTTP esperado:** `201` y `200`.
- **Resultado esperado:** tipo final `WARNING`, historial R4 y outbox con destino `ACCESS`.
- **Evidencia:** respuesta, historial y mensaje de outbox.
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

### UAT-07 — R5: solicitud del catálogo se publica a Peticiones

- **Objetivo:** comprobar clasificación y destino de una solicitud estándar.
- **Precondiciones:** demo sembrada.
- **Entrada:**

  ```json
  {
    "origin": "USER",
    "event_type": "INFORMATION",
    "category": "REQUEST",
    "title": "UAT RUN_ID acceso a colaboración",
    "message": "UAT RUN_ID solicitud estándar del catálogo.",
    "service_code": "demo-collaboration",
    "source_name": "Demo Events Seed - User"
  }
  ```

- **Método/ruta:** `POST $BASE_URL/events`; luego `GET $BASE_URL/events/$EVENT_ID/history`.
- **HTTP esperado:** `201` y `200`.
- **Resultado esperado:** historial R5 y mensaje `event.routed` a `REQUESTS` en la outbox.
- **Evidencia:** respuesta, historial y mensaje de outbox.
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

### UAT-08 — R6: falla puntual se enruta a Incidencias

- **Objetivo:** comprobar que una falla no recurrente inicia restauración del servicio.
- **Precondiciones:** demo sembrada; no hay ocurrencias anteriores con la misma huella.
- **Entrada:**

  ```json
  {
    "origin": "SYSTEM",
    "event_type": "EXCEPTION",
    "category": "FAILURE",
    "title": "UAT RUN_ID búsqueda no disponible",
    "message": "UAT RUN_ID falla puntual de búsqueda.",
    "service_code": "demo-platform-core",
    "source_name": "Demo Events Seed - Platform",
    "impact": "HIGH",
    "urgency": "HIGH"
  }
  ```

- **Método/ruta:** `POST $BASE_URL/events`; luego `GET $BASE_URL/events/$EVENT_ID`.
- **HTTP esperado:** `201` y `200`.
- **Resultado esperado:** prioridad `P1`; `routing` incluye `rule_code=R6`, destino `INCIDENTS`.
- **Evidencia:** respuesta de registro y detalle.
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

### UAT-09 — R8: cambio de configuración se publica a Peticiones

- **Objetivo:** validar que un cambio de infraestructura no se clasifica como petición estándar R5.
- **Precondiciones:** demo sembrada.
- **Entrada:**

  ```json
  {
    "origin": "USER",
    "event_type": "INFORMATION",
    "category": "CHANGE",
    "title": "UAT RUN_ID ampliar almacenamiento",
    "message": "UAT RUN_ID se solicita ampliar la capacidad del volumen.",
    "service_code": "demo-platform-core",
    "source_name": "Demo Events Seed - User"
  }
  ```

- **Método/ruta:** `POST $BASE_URL/events`; luego `GET $BASE_URL/events/$EVENT_ID/history`.
- **HTTP esperado:** `201` y `200`.
- **Resultado esperado:** historial R8 y mensaje de outbox dirigido a `REQUESTS` con `rule_code=R8`.
- **Evidencia:** respuesta, historial y mensaje de outbox.
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

### UAT-10 — R9: evento no clasificado queda para triage manual

- **Objetivo:** comprobar la regla de fallback para un evento sin categoría específica.
- **Precondiciones:** demo sembrada.
- **Entrada:**

  ```json
  {
    "origin": "USER",
    "event_type": "INFORMATION",
    "category": "GENERAL",
    "title": "UAT RUN_ID revisar alerta",
    "message": "UAT RUN_ID evento sin clasificación específica.",
    "service_code": "demo-platform-core",
    "source_name": "Demo Events Seed - User",
    "action_required": true
  }
  ```

- **Método/ruta:** `POST $BASE_URL/events`; luego `GET $BASE_URL/events/$EVENT_ID`.
- **HTTP esperado:** `201` y `200`.
- **Resultado esperado:** tipo final `EXCEPTION`; routing incluye `rule_code=R9`, destino `INCIDENTS`.
- **Evidencia:** respuesta y detalle.
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

### UAT-11 — Deduplicación exacta devuelve el evento existente

- **Objetivo:** verificar que dos llegadas con misma huella no crean eventos abiertos separados.
- **Precondiciones:** demo sembrada; usar una pareja de claves nueva en cada ejecución.
- **Entrada:** usar el mismo cuerpo en ambos POST:

  ```json
  {
    "origin": "SYSTEM",
    "event_type": "WARNING",
    "category": "GENERAL",
    "title": "UAT RUN_ID deduplicación exacta",
    "message": "UAT RUN_ID temperatura elevada en el nodo de ensayo.",
    "service_code": "demo-platform-core",
    "source_name": "Demo Events Seed - Platform",
    "ingestion_key": "RUN_ID-dedup-1"
  }
  ```

  En el segundo POST usar `ingestion_key=RUN_ID-dedup-2`.
- **Método/ruta:** dos `POST $BASE_URL/events`; luego `GET $BASE_URL/events/$EVENT_ID`.
- **HTTP esperado:** `201`, `200` y `200`.
- **Resultado esperado:** ambos POST devuelven el mismo `id`; el detalle muestra
  `occurrence_count=2`.
- **Evidencia:** cuerpos y códigos de las tres respuestas.
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

### UAT-12 — Transición no permitida responde 409

- **Objetivo:** comprobar el conflicto de ciclo de vida desde un estado sin transición a `CLOSED`.
- **Precondiciones:** crear un evento fresco con el cuerpo de UAT-10, reemplazando el título y
  mensaje por valores únicos; conservar `$EVENT_ID` en estado `NEW`; `TOKEN_AGENT` válido.
- **Entrada:** `{"to_state":"IN_PROGRESS"}`.
- **Método/ruta:** `POST $BASE_URL/events/$EVENT_ID/transitions` con `Authorization:
  Bearer $TOKEN_AGENT`.
- **HTTP esperado:** `409`.
- **Resultado esperado:** error de transición inválida; el estado continúa `NEW`.
- **Evidencia:** cuerpo del error y `GET $BASE_URL/events/$EVENT_ID`.
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

### UAT-13 — Asignar sin responsable responde 422

- **Objetivo:** verificar que no se puede asignar un evento sin usuario ni grupo.
- **Precondiciones:** crear un evento fresco como en UAT-10, con título y mensaje únicos;
  `TOKEN_AGENT` válido.
- **Entrada:** `{"to_state":"ASSIGNED"}`.
- **Método/ruta:** `POST $BASE_URL/events/$EVENT_ID/transitions`.
- **HTTP esperado:** `422`.
- **Resultado esperado:** error de validación y estado sin cambios (`NEW`).
- **Evidencia:** error y detalle posterior al intento.
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

### UAT-14 — Rechazo o cancelación sin motivo responde 422

- **Objetivo:** verificar el requisito de `reason` para estados terminales.
- **Precondiciones:** crear un evento fresco como en UAT-10, con título y mensaje únicos; usar
  `TOKEN_AGENT` y dejarlo en `NEW` antes de ambos intentos.
- **Entrada:** enviar `{"to_state":"REJECTED"}` al primero y
  `{"to_state":"CANCELLED"}` al segundo.
- **Método/ruta:** `POST $BASE_URL/events/$EVENT_ID/transitions` para cada evento.
- **HTTP esperado:** `422` en ambas peticiones.
- **Resultado esperado:** ambos eventos conservan `NEW`; el error señala que falta `reason`.
- **Evidencia:** cuerpos de error y detalles.
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

### UAT-15 — Ciclo válido, prioridad y SLA de servicio

- **Objetivo:** verificar asignación, fechas SLA, transiciones permitidas y reapertura.
- **Precondiciones:** `TOKEN_AGENT` válido.
- **Entrada y pasos:**
  1. Crear el evento mediante `POST $BASE_URL/events` (HTTP `201`) con este cuerpo; sustituir
     `RUN_ID` por un valor único:

     ```json
     {
       "origin": "SYSTEM",
       "event_type": "INFORMATION",
       "category": "GENERAL",
       "title": "UAT RUN_ID ciclo de vida",
       "message": "UAT RUN_ID comprobación de prioridad y SLA.",
       "service_code": "demo-platform-core",
       "source_name": "Demo Events Seed - Platform",
       "impact": "HIGH",
       "urgency": "HIGH"
     }
     ```

     Conservar `$EVENT_ID`.
  2. Consultar `GET $BASE_URL/events/$EVENT_ID/transitions` (HTTP `200`).
  3. Enviar sucesivamente estos cuerpos a `POST $BASE_URL/events/$EVENT_ID/transitions`,
     todos con `Authorization: Bearer $TOKEN_AGENT`:

     ```json
     {"to_state":"ASSIGNED","assigned_to_ref":"uat-agent"}
     {"to_state":"IN_PROGRESS"}
     {"to_state":"ON_HOLD"}
     {"to_state":"IN_PROGRESS"}
     {"to_state":"RESOLVED"}
     {"to_state":"CLOSED","closure_code":"SOLVED"}
     {"to_state":"REOPENED"}
     ```

- **HTTP esperado:** `200` por cada transición válida.
- **Resultado esperado:** prioridad `P1`; `sla_policy_id` no nulo; vencimientos de respuesta y
  resolución presentes; secuencia final `REOPENED`. El historial registra las transiciones y la
  asignación. Desde `CLOSED`, el endpoint de transiciones permite `REOPENED`.
- **Evidencia:** respuesta inicial, fechas de SLA, respuestas de transición, detalle e historial.
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

### UAT-16 — Autenticación y permiso de atención

- **Objetivo:** asegurar que la transición requiere JWT y permiso funcional.
- **Precondiciones:** crear un evento fresco como en UAT-10, con título y mensaje únicos;
  disponer de un JWT válido sin `tickets:atender` y de `TOKEN_AGENT` con el permiso.
- **Entrada:** `{"to_state":"ASSIGNED","assigned_to_ref":"uat-agent"}`.
- **Método/ruta:** `POST $BASE_URL/events/$EVENT_ID/transitions`, primero sin token y luego con
  el JWT válido sin permiso.
- **HTTP esperado:** `401` sin JWT y `403` sin el permiso.
- **Resultado esperado:** el estado no cambia en ninguno de los intentos.
- **Evidencia:** ambos cuerpos de error y detalle final.
- **Registro externo:** Estado pendiente · Ejecutor externo: ___ · Fecha: ___ · Commit: ___ · Entorno: ___ · Issue de defecto: ninguna / ___

## Registro de ejecución externa

Completar después de una ejecución real por una persona que no haya implementado Eventos. No
marcar como aprobados los casos no ejecutados; adjuntar o enlazar evidencias sin credenciales.

| Fecha/hora | Ejecutor externo (nombre/equipo) | Entorno | Commit/build | Aprobados | Fallidos | Bloqueados | Issues de defectos |
|---|---|---|---|---:|---:|---:|---|
| Pendiente | Pendiente | Pendiente | Pendiente | — | — | — | — |

| Caso | Estado (Pendiente/Aprobado/Fallido/Bloqueado) | Evidencia | Issue de defecto |
|---|---|---|---|
| UAT-01 | Pendiente | — | — |
| UAT-02 | Pendiente | — | — |
| UAT-03 | Pendiente | — | — |
| UAT-04 | Pendiente | — | — |
| UAT-05 | Pendiente | — | — |
| UAT-06 | Pendiente | — | — |
| UAT-07 | Pendiente | — | — |
| UAT-08 | Pendiente | — | — |
| UAT-09 | Pendiente | — | — |
| UAT-10 | Pendiente | — | — |
| UAT-11 | Pendiente | — | — |
| UAT-12 | Pendiente | — | — |
| UAT-13 | Pendiente | — | — |
| UAT-14 | Pendiente | — | — |
| UAT-15 | Pendiente | — | — |
| UAT-16 | Pendiente | — | — |

**Resumen/aprobación externa:** Pendiente de ejecución.  
**Issues creadas por defectos:** Ninguna registrada todavía; si se encuentra un defecto, abrir
una issue independiente y enlazarla en la fila de caso correspondiente.
