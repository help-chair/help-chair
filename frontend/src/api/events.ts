// API de Eventos. Contrato: contracts/events/openapi.yaml (v1.1, Equipo 1 — PR #362).
// Las rutas completas viven en `/api/events/v1` (el gateway resuelve la empresa por el `Host`).
// Endpoints autenticados (PATCH /events/{id}, /events/notifications) exigen Bearer JWT RS256
// con permiso `tickets:atender`; el cliente los añade automáticamente desde la sesión de Accesos.
import { apiDelete, apiGet, apiPatch, apiPost, apiPut } from './client'

const BASE = '/api/events/v1'

export type EventOrigin = 'USER' | 'SYSTEM'
export type EventType = 'INFORMATION' | 'WARNING' | 'EXCEPTION'
export type EventCategory = 'SECURITY' | 'REQUEST' | 'FAILURE' | 'CHANGE' | 'GENERAL'
export type EventState =
  | 'NEW'
  | 'ASSIGNED'
  | 'IN_PROGRESS'
  | 'ON_HOLD'
  | 'RESOLVED'
  | 'CLOSED'
  | 'REJECTED'
  | 'CANCELLED'
  | 'REOPENED'
export type Priority = 'P1' | 'P2' | 'P3' | 'P4'
export type Impact = 'HIGH' | 'MEDIUM' | 'LOW'
export type Urgency = 'HIGH' | 'MEDIUM' | 'LOW'
export type ClosureCode = 'AUTO_LOGGED' | 'KB_RESOLVED' | 'SOLVED' | 'NOT_APPLICABLE'
export type ServiceImportance = 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW'
export type Destination =
  | 'LOG_ONLY'
  | 'SOLUTION_AUTHOR'
  | 'EVENTS'
  | 'ACCESS'
  | 'REQUESTS'
  | 'INCIDENTS'
  | 'PROBLEMS'

/** Elemento de la lista (`GET /events`), esquema `EventListItem`. */
export interface EventListItem {
  id: string
  origin: EventOrigin
  event_type: EventType
  category: EventCategory
  title: string
  priority: Priority | null
  state: EventState
  service_code: string | null
  destination: Destination | null
  assigned_to_ref: string | null
  occurrence_count: number
  last_seen_at: string
  resolution_due_at: string | null
  created_at: string
}

/** Servicio de negocio asociado al evento (`BusinessService`). */
export interface BusinessService {
  id: number
  code: string
  name: string
  description: string | null
  importance: ServiceImportance
  owner_department_ref: string | null
  is_active: boolean
  created_at: string
  updated_at: string
}

/** Registro de enrutamiento aplicado al evento (`EventDetail.routing[]`). */
export interface EventRoutingEntry {
  destination: Destination
  rule_code: string
  status: string
  remote_id: string | null
  attempts: number
  last_error: string | null
  sent_at: string | null
}

/** Detalle completo del evento (`GET /events/{id}`), esquema `EventDetail`. */
export interface EventDetail {
  id: string
  origin: EventOrigin
  event_type: EventType
  category: EventCategory
  title: string
  message: string
  payload: Record<string, unknown>
  service_code: string | null
  source_name: string | null
  impact: Impact | null
  urgency: Urgency | null
  priority: Priority | null
  state: EventState
  action_required: boolean
  fingerprint: string
  occurrence_count: number
  first_seen_at: string
  last_seen_at: string
  reporter_ref: string | null
  assigned_to_ref: string | null
  assigned_group_ref: string | null
  sla_policy_id: number | null
  response_due_at: string | null
  resolution_due_at: string | null
  resolved_at: string | null
  closed_at: string | null
  closure_code: ClosureCode | null
  state_reason: string | null
  created_at: string
  updated_at: string
  service?: BusinessService
  routing: EventRoutingEntry[]
}

/** Respuesta paginada de `GET /events`. */
export interface EventPage {
  count: number
  next: string | null
  previous: string | null
  results: EventListItem[]
}

export interface EventosFiltros {
  state?: EventState
  event_type?: EventType
  category?: EventCategory
  priority?: Priority
  origin?: EventOrigin
  service_code?: string
  assigned_to_ref?: string
  open?: boolean
  search?: string
  ordering?: string
  limit?: number
  offset?: number
}

export function listarEventos(filtros: EventosFiltros = {}) {
  const query = new URLSearchParams()
  if (filtros.state) query.set('state', filtros.state)
  if (filtros.event_type) query.set('event_type', filtros.event_type)
  if (filtros.category) query.set('category', filtros.category)
  if (filtros.priority) query.set('priority', filtros.priority)
  if (filtros.origin) query.set('origin', filtros.origin)
  if (filtros.service_code) query.set('service_code', filtros.service_code)
  if (filtros.assigned_to_ref) query.set('assigned_to_ref', filtros.assigned_to_ref)
  if (filtros.open !== undefined) query.set('open', String(filtros.open))
  if (filtros.search) query.set('search', filtros.search)
  if (filtros.ordering) query.set('ordering', filtros.ordering)
  if (filtros.limit !== undefined) query.set('limit', String(filtros.limit))
  if (filtros.offset !== undefined) query.set('offset', String(filtros.offset))
  const sufijo = query.toString()
  return apiGet<EventPage>(`${BASE}/events${sufijo ? `?${sufijo}` : ''}`)
}

export function obtenerEvento(id: string) {
  return apiGet<EventDetail>(`${BASE}/events/${encodeURIComponent(id)}`)
}

// ─── Gestión de eventos (requiere JWT con permiso tickets:atender) ───────────

/** Campos editables de un evento. Al menos uno debe estar presente. */
export interface EventUpdate {
  assigned_to_ref?: string | null
  assigned_group_ref?: string | null
  impact?: Impact | null
  urgency?: Urgency | null
  category?: EventCategory | null
  note?: string | null
}

/**
 * Actualiza campos de gestión de un evento (`PATCH /events/{id}`).
 * Si se asigna usuario/grupo desde `NEW` o `REOPENED`, el evento pasa a `ASSIGNED`.
 * Requiere Bearer JWT con permiso `tickets:atender`.
 */
export function actualizarEvento(id: string, cambios: EventUpdate) {
  return apiPatch<EventDetail>(`${BASE}/events/${encodeURIComponent(id)}`, cambios)
}

// ─── Notificaciones in-app (requiere JWT — solo ve las propias) ──────────────

/** Estados posibles de una notificación. */
export type NotificationEventState = Extract<EventState, 'NEW' | 'ASSIGNED'>

/** Notificación in-app disparada al asignar o reasignar un evento. */
export interface EventNotification {
  id: string
  event_id: string
  state: NotificationEventState
  /** Referencia al responsable asignado (sub del JWT del destinatario). */
  recipient_ref: string
  read: boolean
  created_at: string
}

/** Respuesta paginada de `GET /events/notifications`. */
export interface EventNotificationPage {
  count: number
  next: string | null
  previous: string | null
  results: EventNotification[]
}

/** Cuerpo de `PATCH /events/notifications/{id}`. */
export interface EventNotificationRead {
  read: boolean
}

/**
 * Lista las notificaciones del agente autenticado (`GET /events/notifications`).
 * El backend filtra automáticamente por `sub` del JWT; solo devuelve las propias.
 */
export function listarNotificaciones() {
  return apiGet<EventNotificationPage>(`${BASE}/events/notifications`)
}

/**
 * Marca una notificación como leída o no leída (`PATCH /events/notifications/{id}`).
 * Las notificaciones de otros agentes devuelven 404.
 */
export function marcarNotificacionLeida(id: string, leida: boolean) {
  return apiPatch<EventNotification>(`${BASE}/events/notifications/${encodeURIComponent(id)}`, {
    read: leida,
  } satisfies EventNotificationRead)
}

// ─── Configuración de Servicios y Matriz de Prioridad (requiere JWT admin) ────

export interface BusinessServiceConfigPage {
  count: number
  next: string | null
  previous: string | null
  results: BusinessService[]
}

export interface BusinessServiceCreate {
  code: string
  name: string
  description?: string
  importance: ServiceImportance
  owner_department_ref?: string | null
  is_active?: boolean
}

export interface BusinessServicePatch {
  name?: string
  description?: string
  importance?: ServiceImportance
  owner_department_ref?: string | null
  is_active?: boolean
}

export interface PriorityMatrixCell {
  impact: Impact
  urgency: Urgency
  priority: Priority
}

export interface PriorityMatrixPage {
  items: PriorityMatrixCell[]
}

export function listarServicios(filtros: { limit?: number; offset?: number } = {}) {
  const query = new URLSearchParams()
  if (filtros.limit !== undefined) query.set('limit', String(filtros.limit))
  if (filtros.offset !== undefined) query.set('offset', String(filtros.offset))
  const sufijo = query.toString()
  return apiGet<BusinessServiceConfigPage>(`${BASE}/services${sufijo ? `?${sufijo}` : ''}`)
}

export function crearServicio(datos: BusinessServiceCreate) {
  return apiPost<BusinessService>(`${BASE}/services`, datos)
}

export function actualizarServicio(id: number, cambios: BusinessServicePatch) {
  return apiPatch<BusinessService>(`${BASE}/services/${id}`, cambios)
}

export function eliminarServicio(id: number) {
  return apiDelete<void>(`${BASE}/services/${id}`)
}

export function obtenerMatrizPrioridad() {
  return apiGet<PriorityMatrixPage>(`${BASE}/priority-matrix`)
}

export function actualizarCeldaMatriz(impact: Impact, urgency: Urgency, priority: Priority) {
  return apiPut<PriorityMatrixCell>(`${BASE}/priority-matrix/${impact}/${urgency}`, { priority })
}
