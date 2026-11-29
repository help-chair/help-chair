// Catálogos y utilidades del módulo de Eventos (contracts/events/openapi.yaml).
// Los eventos vienen siempre de services/events: aquí no hay datos de ejemplo.
import type { BadgeProps } from '@/components/ui/badge'
import type {
  ClosureCode,
  Destination,
  EventCategory,
  EventState,
  EventType,
  Impact,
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
