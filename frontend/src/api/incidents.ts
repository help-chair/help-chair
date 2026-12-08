// API de Incidencias. Contrato: contracts/incidents/openapi.yaml (Equipo 4).
import { apiGet, apiPatch, apiPost } from './client'

const BASE = '/api/incidents/v1'

export type Impact = 'alto' | 'medio' | 'bajo'
export type Urgency = 'alta' | 'media' | 'baja'
export type Priority = 'P1' | 'P2' | 'P3' | 'P4'
export type IncidentStatus =
  | 'nuevo'
  | 'asignado'
  | 'en_proceso'
  | 'en_espera'
  | 'resuelto'
  | 'cerrado'
  | 'rechazado'
  | 'cancelado'
  | 'reabierto'

export interface Incident {
  id: number
  code: string
  title: string
  description?: string
  impact: Impact
  urgency: Urgency
  priority: Priority
  status?: IncidentStatus
  affected_service?: string
  reported_by: string
  assigned_to?: string
  assignment_group?: string
  source_event_id?: string
  problem_id?: string
  sla_due_at?: string | null
  /** Estado del SLA de resolución (v1). */
  sla_status?: SlaStatus
  /** SLA de atención (v1): vence si nadie asigna el caso o lo saca de «nuevo» a tiempo. */
  response_due_at?: string | null
  responded_at?: string | null
  response_status?: ResponseStatus
  /** Nivel de soporte 1–3 (v1); sube al escalar. */
  support_level?: 1 | 2 | 3
  status_reason?: string
  resolution_notes?: string
  company_id?: string
  created_at: string
  updated_at: string
  resolved_at?: string | null
  closed_at?: string | null
}

export type SlaStatus =
  'sin_sla' | 'en_tiempo' | 'por_vencer' | 'vencido' | 'pausado' | 'cumplido' | 'incumplido'
export type ResponseStatus = 'sin_sla' | 'pendiente' | 'vencida' | 'cumplida' | 'incumplida'

/** Escalamiento registrado por el servicio (`/escalations/`). */
export interface IncidentEscalation {
  id: number
  incident: number
  incident_code: string
  level: 1 | 2 | 3
  reason: string
  escalated_by: string
  automatic: boolean
  escalated_at: string
  /** Vacío mientras la llamada al cargo mayor siga pendiente. */
  called_at: string | null
}

export interface PaginatedEscalationList {
  count: number
  next: string | null
  previous: string | null
  results: IncidentEscalation[]
}

export interface PaginatedIncidentList {
  count: number
  next: string | null
  previous: string | null
  results: Incident[]
}

export interface IncidentCreateInput {
  title: string
  description?: string
  impact: Impact
  urgency: Urgency
  affected_service?: string
  reported_by: string
  assigned_to?: string
  assignment_group?: string
  source_event_id?: string
  problem_id?: string
}

export type IncidentPatchInput = Partial<IncidentCreateInput> & {
  status?: IncidentStatus
}

/** `GET /incidents/`: paginada (50 por página), P1 primero y luego del más reciente al más antiguo. */
export function listarIncidentes(
  filtros: {
    status?: IncidentStatus
    priority?: Priority
    assigned_to?: string
    /** Página de resultados (desde 1). */
    page?: number
  } = {},
) {
  const query = new URLSearchParams()
  if (filtros.status) query.set('status', filtros.status)
  if (filtros.priority) query.set('priority', filtros.priority)
  if (filtros.assigned_to) query.set('assigned_to', filtros.assigned_to)
  if (filtros.page && filtros.page > 1) query.set('page', String(filtros.page))
  const sufijo = query.toString()
  return apiGet<PaginatedIncidentList>(`${BASE}/incidents/${sufijo ? `?${sufijo}` : ''}`)
}

export function crearIncidente(datos: IncidentCreateInput) {
  return apiPost<Incident>(`${BASE}/incidents/`, datos)
}

export function actualizarIncidente(id: number, datos: IncidentPatchInput) {
  return apiPatch<Incident>(`${BASE}/incidents/${id}/`, datos)
}

/** `GET /escalations/`: escalamientos (los más recientes primero), filtrables por incidente. */
export function listarEscalamientos(
  filtros: { incident?: number; pending?: boolean; page?: number } = {},
) {
  const query = new URLSearchParams()
  if (filtros.incident) query.set('incident', String(filtros.incident))
  if (filtros.pending !== undefined) query.set('pending', String(filtros.pending))
  if (filtros.page && filtros.page > 1) query.set('page', String(filtros.page))
  const sufijo = query.toString()
  return apiGet<PaginatedEscalationList>(`${BASE}/escalations/${sufijo ? `?${sufijo}` : ''}`)
}

/** `POST /escalations/{id}/mark-called/`: registra la llamada al cargo mayor. */
export function marcarLlamada(id: number) {
  return apiPost<IncidentEscalation>(`${BASE}/escalations/${id}/mark-called/`, {})
}
