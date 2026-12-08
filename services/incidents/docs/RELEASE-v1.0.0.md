# incidents/v1.0.0

Primera versión estable del servicio de Incidencias de Help Chair (ITIL v4 · Incident
Management). Cubre el registro y el ciclo de vida completo del incidente, su SLA, el
escalamiento, la encuesta de satisfacción y la integración con Eventos, Accesos y Problemas.

## Qué entrega

**Ciclo de vida ITIL.** Nueve estados con transiciones validadas (`nuevo → asignado →
en_proceso ⇄ en_espera → resuelto → cerrado`, más `reabierto`, `rechazado` y `cancelado`).
La prioridad P1–P4 sale siempre de la matriz impacto × urgencia. Rechazar, cancelar o reabrir
exige motivo, y la resolución admite notas. Cada cambio queda en el historial con quién, qué,
antes, después y cuándo.

**SLA de resolución.** La fecha objetivo se toma de Eventos cuando el evento la trae
(`resolution_due_at`, D-11) o se calcula por prioridad (P1 4 h, P2 8 h, P3 24 h y P4 72 h,
configurable). El reloj se pausa en `en_espera`. La API expone `sla_status` y permite filtrar
los vencidos. El monitor `check_sla` avisa cuando el SLA está por vencer, marca el vencimiento
y escala un nivel automáticamente.

**Escalamiento.** Tres niveles de soporte. Se escala a mano (`POST …/escalate/`), desde el
frontend (grupo `nivel-N`) o de forma automática por SLA. Cada escalamiento queda registrado
y pendiente de llamada al cargo mayor (`/escalations/`, `mark-called`).

**Encuesta de satisfacción.** Calificación de 1 a 5 que responde quien reportó, una sola
vez, cuando el incidente está resuelto o cerrado; si estaba resuelto, lo cierra.

**Notificaciones.** Correo (`send_mail`, Mailpit en testing) al registrar y al resolver
(al reportante), y en escalamientos y alertas de SLA (a la mesa de servicio). Se envían
después del commit y un fallo de correo nunca rompe la operación.

**Seguridad.** JWT RS256 de Accesos verificado con su JWKS o su clave pública. Se pide
permiso, no rol: `tickets:ver`, `tickets:atender` y `tickets:escalar`. El usuario final
solo ve y registra sus incidentes, y un token de otra empresa se rechaza. Quién hizo cada
cambio sale del token, sin posibilidad de suplantarlo.

**Integración.**
- Eventos → Incidencias por HTTP (idempotente por `source_event_id`) y por NATS JetStream
  (`events.routed.incidents`, reglas R6 y R9).
- Incidencias → Problemas: `incident.observed` mediante outbox transaccional y JetStream
  (`incidents.incident.observed`), según `contracts/messages/incidents-problems/`.

## Contrato

`contracts/incidents/openapi.yaml` v1.0.0: **8 rutas** y 11 operaciones bajo
`/api/incidents/v1/`, todas con `bearerAuth`. El contrato se genera desde el código y una
prueba falla si se separan. Los cambios respecto al v0 son compatibles: solo se agregan
campos de lectura, rutas nuevas y campos opcionales de escritura. La única regla nueva al
escribir es el motivo obligatorio para rechazar, cancelar o reabrir, y el frontend actual
no usa esas transiciones.

## Despliegue

- Migraciones `0002`–`0007`. La `0007` calcula el SLA de los incidentes abiertos que ya existían.
- Helm (`services/incidents.yaml`): API más tres workers, `incidents-sla`, `incidents-outbox`
  e `incidents-consumer`.
- Variables nuevas: `JWT_JWKS_URL` o `JWT_PUBLIC_KEY`, `JWT_ISSUER`, `INCIDENT_SLA_*`,
  `INCIDENT_ALERT_EMAILS`, `INCIDENT_NOTIFICATIONS_ENABLED`, `EMAIL_*` y `INCIDENT_EVENTS_*`
  / `INCIDENT_OUTBOX_*` (ver `.env.example`).
- Verificación: `make smoke` con `INCIDENTS_URL` y `SMOKE_TOKEN`.

## Calidad

- 159 pruebas y 92 % de cobertura (`make test`), y `ruff` sin hallazgos.
- Smoke de punta a punta contra el servidor levantado: registrar → asignar → escalar →
  resolver → historial → cerrar.

## Integra

- #436: historial de cambios y PostgreSQL con Podman.
- #541: integración con Eventos y Problemas.
- #50: escalamiento manual.
- #504: queda cubierto por la integración de #541.

## Pendiente para v1.1

- Categorías de incidentes (#27).
- SLA con horario laboral y festivos.
- Notificaciones dentro de la aplicación.
