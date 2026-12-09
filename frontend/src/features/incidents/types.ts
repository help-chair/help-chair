// Tipos del módulo de Incidencias (ITIL v4 · Incident Management).
// Los del contrato (contracts/incidents/openapi.yaml) viven en src/api/incidents.ts; estos son
// los de la vista, que se arman a partir de un `Incident` en features/incidents/api.ts.
import type { IncidentStatus } from '@/api/incidents'

export type Channel = 'email' | 'telefono'
export type Urgency = 'alta' | 'media' | 'baja'
/** Prioridad de la vista: `urgente` = P1, `alta` = P2, `media` = P3, `baja` = P4 del contrato. */
export type Priority = 'urgente' | 'alta' | 'media' | 'baja'
export type Impact = 'alto' | 'medio' | 'bajo'
export type TicketStatus = 'abierto' | 'cerrado'

/** Nivel de soporte que atiende el caso. Al escalar sube un nivel, hasta el 3. */
export type EscalationLevel = 1 | 2 | 3

export interface Ticket {
  /** Código legible del contrato (`code`, p. ej. INC-000042). */
  id: string
  /** `id` numérico del contrato: es el que usan las rutas `/incidents/{id}/`. */
  apiId: number
  /** Estado ITIL real del servicio; `status` es su versión simplificada para la tabla. */
  estadoItil: IncidentStatus
  /** Agente asignado (`assigned_to`, ID de Accesos), si lo hay. */
  assignedTo?: string
  /** Problema vinculado en el servicio de Problemas (`problem_id`), si ya se registró. */
  problemId?: string
  /** Servicio del catálogo afectado (`affected_service`), si se indicó. */
  affectedService?: string
  /** Vencimiento del SLA (`sla_due_at`); `null` mientras el servicio no lo calcule. */
  slaDueAt?: string | null
  /** SLA de atención (v1): `vencida` = nadie lo ha atendido y ya pasó su límite. */
  responseStatus?: 'sin_sla' | 'pendiente' | 'vencida' | 'cumplida' | 'incumplida'
  /** Fecha de registro en formato ISO 8601. */
  createdAt: string
  requesterId: string
  requesterName: string
  channel: Channel
  description: string
  urgency: Urgency
  priority: Priority
  impact: Impact
  status: TicketStatus
  level: EscalationLevel
  /** Nombre del archivo de evidencia, si se adjuntó. */
  evidenceName?: string
  /** Fecha de cierre en formato ISO 8601. */
  closedAt?: string
}

/** Aviso para que Incidentes llame a un cargo mayor porque un nivel no resolvió el caso. */
export interface Escalation {
  id: string
  /** `id` numérico del escalamiento en el servicio (para «marcar como llamado»). */
  apiId?: number
  ticketId: string
  level: Exclude<EscalationLevel, 1>
  /** Fecha del escalamiento en formato ISO 8601. */
  escalatedAt: string
  /** Fecha en que Incidentes hizo la llamada; vacía mientras siga pendiente. */
  calledAt?: string
  /** Lo escaló el monitor de SLA, no una persona. */
  automatic?: boolean
}

/**
 * Lo que captura el modal «Abrir ticket». La prioridad no se captura: el servicio la calcula
 * con la matriz impacto × urgencia (`priority` es de solo lectura en el contrato).
 */
export type NewTicketInput = Pick<
  Ticket,
  | 'requesterId'
  | 'requesterName'
  | 'channel'
  | 'description'
  | 'urgency'
  | 'impact'
  | 'affectedService'
  | 'evidenceName'
>
