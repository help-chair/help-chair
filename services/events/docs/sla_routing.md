# Snapshot de SLA en `event.routed` y cálculo de vencimientos

## Propósito
Garantizar que cuando `services/events` enruta un evento hacia consumidores externos (como `services/incidents` vía `destination: "INCIDENTS"`), el mensaje `event.routed` incluya el snapshot de la política SLA aplicada y las fechas límite calculadas, evitando que los consumidores adivinen o recalculen de forma inconsistente los tiempos de atención y resolución.

## Contrato y payload (`event.routed` v1)
En `contracts/messages/event-envelope.json` (`#/$defs/EventRoutedPayload`) y `services/events/events/outbox/messages.py` (`routed_payload`), se incluyen como campos opcionales/compatibles:

- `sla_policy_id` (`integer | null`): ID de la `SlaPolicy` aplicada en Eventos.
- `response_minutes` (`integer | null`): minutos objetivo de atención/respuesta.
- `resolution_minutes` (`integer | null`): minutos objetivo de resolución.
- `uses_business_hours` (`boolean | null`): indica si la política requiere horario laboral configurado por empresa.
- `response_due_at` (`string | null`, ISO 8601): fecha/hora límite calculada para la primera atención.
- `resolution_due_at` (`string | null`, ISO 8601): fecha/hora límite calculada para la resolución.

## Cálculo de vencimientos en Eventos
- `resolve_sla(service, priority, base_dt)` en `services/events/events/services/priority.py` resuelve primero la política específica del `BusinessService` y, si no existe, la política general (`service=None`) para la `priority` indicada.
- `compute_sla_due_dates(policy, base_dt)` calcula `response_due_at` y `resolution_due_at` sumando los minutos correspondientes a partir de `base_dt`.
- **Horario laboral (`uses_business_hours`):** aún no existe una regla de horario laboral configurada por empresa; si una política tiene `uses_business_hours=True`, `compute_sla_due_dates` lanza `BusinessHoursNotConfiguredError` en vez de calcular silenciosamente en tiempo corrido (`24x7`) como si aplicara horario laboral.

## Verificación
- Pruebas unitarias y de integración en `services/events/tests/test_dispatch.py`, `services/events/tests/test_priority.py` y `services/events/tests/test_outbox.py` (validación contra `contracts/messages/event-envelope.json`).
- Comandos de validación:
  ```bash
  cd services/events && make lint && make test
  ```
