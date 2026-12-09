import type { IncidentStatus } from '@/api/incidents'
import type { BadgeProps } from '@/components/ui/badge'
import type {
  Channel,
  Escalation,
  EscalationLevel,
  Impact,
  Priority,
  Ticket,
  Urgency,
} from './types'

// Catálogos y cálculos del módulo. Los incidentes vienen siempre de services/incidents
// (contracts/incidents/openapi.yaml): aquí no hay datos de ejemplo.

export type BadgeVariant = NonNullable<BadgeProps['variant']>

export interface Option<T extends string> {
  value: T
  label: string
  variant: BadgeVariant
}

export const CHANNEL_LABEL: Record<Channel, string> = { email: 'Email', telefono: 'Teléfono' }

export const URGENCY_OPTIONS: Option<Urgency>[] = [
  { value: 'alta', label: 'Alta', variant: 'exception' },
  { value: 'media', label: 'Media', variant: 'warning' },
  { value: 'baja', label: 'Baja', variant: 'success' },
]

/** Prioridades con las etiquetas del contrato (P1 Crítica … P4 Baja). */
export const PRIORITY_OPTIONS: Option<Priority>[] = [
  { value: 'urgente', label: 'P1 · Crítica', variant: 'exception' },
  { value: 'alta', label: 'P2 · Alta', variant: 'warning' },
  { value: 'media', label: 'P3 · Media', variant: 'info' },
  { value: 'baja', label: 'P4 · Baja', variant: 'request' },
]

export const IMPACT_OPTIONS: Option<Impact>[] = [
  { value: 'alto', label: 'Alto', variant: 'exception' },
  { value: 'medio', label: 'Medio', variant: 'warning' },
  { value: 'bajo', label: 'Bajo', variant: 'success' },
]

/**
 * Matriz de prioridad ITIL v4 (impacto × urgencia), la misma de
 * services/incidents/incidents/priority.py. Solo se usa para mostrar la prioridad antes de
 * registrar: el servicio la vuelve a calcular y su respuesta es la que se guarda.
 */
const MATRIZ_PRIORIDAD: Record<Impact, Record<Urgency, Priority>> = {
  alto: { alta: 'urgente', media: 'alta', baja: 'media' },
  medio: { alta: 'alta', media: 'media', baja: 'baja' },
  bajo: { alta: 'media', media: 'baja', baja: 'baja' },
}

export function prioridadCalculada(impact: Impact, urgency: Urgency): Priority {
  return MATRIZ_PRIORIDAD[impact][urgency]
}

/** Estados ITIL del contrato (`IncidentStatus`). */
export const ESTADO_ITIL_LABEL: Record<IncidentStatus, string> = {
  nuevo: 'Nuevo',
  asignado: 'Asignado',
  en_proceso: 'En proceso',
  en_espera: 'En espera',
  resuelto: 'Resuelto',
  cerrado: 'Cerrado',
  rechazado: 'Rechazado',
  cancelado: 'Cancelado',
  reabierto: 'Reabierto',
}

export function findOption<T extends string>(options: Option<T>[], value: T): Option<T> {
  return options.find((option) => option.value === value) ?? options[0]
}

/** Punto de color de cada tono, con los mismos tokens ITIL que usa el `Badge`. */
export const TONE_DOT: Record<BadgeVariant, string> = {
  default: 'bg-slate-400',
  outline: 'bg-slate-400',
  info: 'bg-itil-info',
  warning: 'bg-itil-warning',
  exception: 'bg-itil-exception',
  success: 'bg-itil-success',
  request: 'bg-itil-request',
}

/** Color de las barras del indicador de nivel. */
export const LEVEL_TONE: Record<EscalationLevel, string> = {
  1: TONE_DOT.info,
  2: TONE_DOT.warning,
  3: TONE_DOT.exception,
}

/** A quién debe llamar Incidentes según el nivel al que se escaló el caso. */
export const CALL_TARGET: Record<Escalation['level'], string> = {
  2: 'a un supervisor',
  3: 'al jefe de área',
}

// Evidencia: los formatos y el límite que muestra el diseño.
export const EVIDENCE_ACCEPT = '.png,.jpg,.jpeg,.pdf,.txt'
export const EVIDENCE_MAX_BYTES = 10 * 1024 * 1024

/** Devuelve por qué se rechaza el archivo, o `null` si es válido. */
export function evidenceError(file: File): string | null {
  const extension = file.name.slice(file.name.lastIndexOf('.')).toLowerCase()
  if (!EVIDENCE_ACCEPT.split(',').includes(extension)) {
    return 'Formato no permitido. Usa PNG, JPG, PDF o TXT.'
  }
  if (file.size > EVIDENCE_MAX_BYTES) {
    return 'El archivo pesa más de 10 MB. Elige uno más ligero.'
  }
  return null
}

const MINUTE = 60_000
const HOUR = 60 * MINUTE

/** Indicadores de la fila superior; se calculan solos a partir de los tickets. */
export function computeMetrics(tickets: Ticket[], now: number) {
  const open = tickets.filter((ticket) => ticket.status === 'abierto')
  const today = new Date(now).toDateString()
  return {
    open: open.length,
    newLastHour: open.filter((ticket) => now - Date.parse(ticket.createdAt) < HOUR).length,
    closedToday: tickets.filter(
      (ticket) => ticket.closedAt && new Date(ticket.closedAt).toDateString() === today,
    ).length,
    urgentActive: open.filter((ticket) => ticket.priority === 'urgente').length,
    escalated: open.filter((ticket) => ticket.level > 1).length,
    atMaxLevel: open.filter((ticket) => ticket.level === 3).length,
  }
}

export type Metrics = ReturnType<typeof computeMetrics>

const timeFormatter = new Intl.DateTimeFormat('es-MX', {
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})

export function formatTime(iso: string) {
  return timeFormatter.format(new Date(iso))
}

const dateTimeFormatter = new Intl.DateTimeFormat('es-MX', {
  day: 'numeric',
  month: 'short',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})

/** «30 nov, 14:05» */
export function formatDateTime(iso: string) {
  return dateTimeFormatter.format(new Date(iso)).replace('.', '')
}

export function formatElapsed(iso: string, now: number) {
  const minutes = Math.max(0, Math.floor((now - Date.parse(iso)) / MINUTE))
  if (minutes < 1) return 'hace un momento'
  if (minutes < 60) return `hace ${minutes} min`
  return `hace ${Math.floor(minutes / 60)} h`
}

export function formatFileSize(bytes: number) {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}
