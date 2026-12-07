# Revisión de integración de contratos Issue #506

Estado: revisión técnica local contra los contratos compartidos existentes.

## 1. Consumo de Events

Subject de entrada: `events.routed.incidents`.

Stream esperado: `EVENTS`.

Consumer durable configurado mediante `INCIDENT_EVENTS_DURABLE`;
el valor local predeterminado es `incidents-events-v1`.

Incidents acepta exclusivamente:

- `type: event.routed`
- `version: 1`
- `origin: events`
- `payload.destination: INCIDENTS`
- `payload.rule_code: R6` (incidente) o `R9` (triage manual; la descripción lleva el aviso)

## 2. Envelope y payload

El envelope debe cumplir `contracts/messages/event-envelope.json`, incluyendo `id`,
`type`, `version`, `origin`, `timestamp`, `occurred_at` y `payload`.

Campos requeridos del payload `event.routed` utilizados por Incidents:

- `event_id`
- `destination`
- `rule_code`
- `event_type`
- `category`
- `state`
- `title`
- `message`
- `action_required`
- `occurrence_count`
- `fingerprint`
- `first_seen_at`
- `last_seen_at`

Campos opcionales utilizados:

- `priority`
- `impact`
- `urgency`
- `service_code`
- `reporter_ref`
- `payload`

No se crea una incidencia si falta `title` o `message`. Si falta `service_code` la incidencia
se crea igual, pero no se emite `incident.observed` (el contrato hacia Problemas exige el
servicio y prohíbe inventarlo). Si llega `resolution_due_at`, se usa como SLA (`sla_source=events`).

## 3. Idempotencia de entrada

`message.id` es el UUID del envelope publicado por Events. Se persiste de forma única
en `ReceivedEvent.message_id`.

`payload.event_id` es el identificador del evento original. Se conserva en
`Incident.source_event_id` y se persiste de forma única en `ProcessedEvent.source_event_id`.

El mismo `message.id` con contenido diferente se considera conflicto y se rechaza sin
modificar registros existentes. El mismo `payload.event_id` siempre debe resolver a una
sola incidencia.

## 4. Publicación hacia Problems

Subject de salida: `incidents.incident.observed`.

Stream esperado: `INCIDENTS`.

Payload requerido:

```json
{
  "company_ref": "empresa-demo",
  "incident_ref": "42",
  "created_at": "2026-11-24T12:00:00Z",
  "affected_service": "pagos",
  "source_event_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7"
}
```

El envelope completo:

```json
{
  "id": "00000000-0000-4000-8000-000000000036",
  "type": "incident.observed",
  "version": 1,
  "origin": "incidents",
  "timestamp": "2026-11-24T12:00:01Z",
  "occurred_at": "2026-11-24T12:00:00Z",
  "correlation_id": null,
  "payload": {
    "company_ref": "empresa-demo",
    "incident_ref": "42",
    "created_at": "2026-11-24T12:00:00Z",
    "affected_service": "pagos",
    "source_event_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7"
  }
}
```

## 5. ACK, NAK y TERM

- ACK solo después de persistir la incidencia, las claves de idempotencia y el Outbox.
- TERM para envelopes inválidos, incompatibles o conflictos definitivos.
- NAK para errores temporales de base de datos o procesamiento.

## 6. Garantías

La publicación implementada ofrece al menos una entrega. NATS puede entregar el mismo
UUID más de una vez si la confirmación a NATS ocurrió pero la actualización PostgreSQL
falló. JetStream deduplica dentro de su ventana mediante `Nats-Msg-Id`; Problems debe
deduplicar persistentemente por el UUID del envelope.

## 7. Confirmaciones pendientes de Events

- Confirmar que publica eventos con destino `INCIDENTS`.
- Confirmar que usa `events.routed.incidents`.
- Confirmar que el stream `EVENTS` acepta ese subject.
- Confirmar que el envelope cumple `event-envelope.json`.
- ~~Confirmar qué reglas además de `R6` pueden determinar la creación de una incidencia.~~
  Resuelto en v1.0.0: R6 y R9, igual que la entrega por HTTP de Eventos.

## 8. Confirmaciones pendientes de Problems

- Confirmar que acepta `incidents.incident.observed`.
- Confirmar que el stream `INCIDENTS` acepta ese subject.
- Confirmar consumo de `incident.observed.v1`.
- Confirmar validación del envelope compartido.
- Confirmar deduplicación persistente por `message.id`.
- Confirmar interpretación de `company_ref`, `incident_ref`, `affected_service` y
  `source_event_id`.

## 9. Incompatibilidades conocidas

El esquema `incident.observed.v1.schema.json` continúa identificado como propuesta de
contrato pendiente de revisión. Incidents lo implementa localmente sin modificar el
archivo compartido.

No se ha acreditado una integración real con NATS ni una prueba real con PostgreSQL.
