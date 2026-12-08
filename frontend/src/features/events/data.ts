// Catálogos y utilidades del módulo de Eventos (contracts/events/openapi.yaml).
// Los eventos vienen siempre de services/events: aquí no hay datos de ejemplo.
import type { BadgeProps } from '@/components/ui/badge'
import type {
  ClosureCode,
  Destination,
  EventActorType,
  EventCategory,
  EventHistoryChangeType,
  EventSourceKind,
  EventState,
  EventType,
  Impact,
  KbResponseStatus,
  RecurrenceAction,
  ServiceImportance,
} from './types'

export const TIPO_BADGE: Record<EventType, NonNullable<BadgeProps['variant']>> = {
  INFORMATION: 'info',
  WARNING: 'warning',
  EXCEPTION: 'exception',
}

export const TIPO_LABEL: Record<EventType, string> = {
  INFORMATION: 'Informativo',
  WARNING: 'Advertencia',
  EXCEPTION: 'Excepción',
}

export const CATEGORIA_LABEL: Record<EventCategory, string> = {
  SECURITY: 'Seguridad',
  REQUEST: 'Petición',
  FAILURE: 'Falla',
  CHANGE: 'Cambio',
  GENERAL: 'General',
}

export const DESTINO_LABEL: Record<Destination, string> = {
  LOG_ONLY: 'Solo registro',
  SOLUTION_AUTHOR: 'Autor de la solución (KB)',
  EVENTS: 'Registro y vigilancia',
  ACCESS: 'Accesos / Seguridad',
  REQUESTS: 'Peticiones',
  INCIDENTS: 'Incidencias',
  PROBLEMS: 'Problemas',
}

export const ESTADO_LABEL: Record<EventState, string> = {
  NEW: 'Nuevo',
  ASSIGNED: 'Asignado',
  IN_PROGRESS: 'En proceso',
  ON_HOLD: 'En espera',
  RESOLVED: 'Resuelto',
  CLOSED: 'Cerrado',
  REJECTED: 'Rechazado',
  CANCELLED: 'Cancelado',
  REOPENED: 'Reabierto',
}

export const IMPACTO_URGENCIA_LABEL: Record<Impact, string> = {
  HIGH: 'Alto',
  MEDIUM: 'Medio',
  LOW: 'Bajo',
}

export const CIERRE_LABEL: Record<ClosureCode, string> = {
  AUTO_LOGGED: 'Registrado automáticamente',
  KB_RESOLVED: 'Resuelto por la KB',
  SOLVED: 'Resuelto',
  NOT_APPLICABLE: 'No aplica',
}

export const IMPORTANCIA_SERVICIO_LABEL: Record<ServiceImportance, string> = {
  CRITICAL: 'Crítica',
  HIGH: 'Alta',
  MEDIUM: 'Media',
  LOW: 'Baja',
}

export const CAMBIO_HISTORIAL_LABEL: Record<EventHistoryChangeType, string> = {
  STATE_CHANGE: 'Cambio de estado',
  ASSIGNMENT: 'Asignación',
  PRIORITY_CHANGE: 'Cambio de prioridad',
  CLASSIFICATION: 'Clasificación',
  ROUTING: 'Enrutamiento',
  NOTE: 'Nota',
  SYSTEM: 'Sistema',
}

export const ACTOR_LABEL: Record<EventActorType, string> = {
  USER: 'Usuario',
  SYSTEM: 'Sistema',
  RULE: 'Regla',
}

export const KB_RESPUESTA_LABEL: Record<KbResponseStatus, string> = {
  AWAITING_FEEDBACK: 'Esperando encuesta',
  RESOLVED: 'Resuelto por la KB',
  NOT_RESOLVED: 'No resolvió el problema',
  EXPIRED: 'Encuesta vencida',
}

export const ACCION_RECURRENCIA_LABEL: Record<RecurrenceAction, string> = {
  WATCH_ALERT: 'Vigilar y alertar',
  CREATE_PROBLEM: 'Crear problema',
}

export const TIPO_FUENTE_LABEL: Record<EventSourceKind, string> = {
  SERVICE: 'Servicio',
  WEBHOOK: 'Webhook',
  USER_FORM: 'Formulario de usuario',
  INTERNAL: 'Interno',
}

/** «15 min», «4 h», «1 h 30 min» */
export function formatearMinutos(minutos: number): string {
  if (minutos < 60) return `${minutos} min`
  const horas = Math.floor(minutos / 60)
  const resto = minutos % 60
  return resto === 0 ? `${horas} h` : `${horas} h ${resto} min`
}

/** «11:15» */
export function hora(iso: string) {
  return new Date(iso).toLocaleTimeString('es-MX', { hour: '2-digit', minute: '2-digit' })
}

/** «28 nov 2026, 18:23» */
export function fechaHora(iso: string | null | undefined) {
  if (!iso) return '—'
  return new Date(iso).toLocaleString('es-MX', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}
