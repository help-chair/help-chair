// Integración del módulo de Incidencias con services/incidents (contracts/incidents/openapi.yaml).
// Sin datos de ejemplo: si el servicio no responde, la pantalla muestra el error y permite reintentar.
import {
  actualizarIncidente,
  crearIncidente,
  listarEscalamientos,
  listarIncidentes,
  marcarLlamada,
  type Incident,
  type IncidentEscalation,
  type IncidentPatchInput,
  type IncidentStatus,
} from '@/api/incidents'
import { crearProblema, vincularIncidenteProblema } from '@/api/problems'
import type { Prioridad as PrioridadProblema } from '@/features/problems/types'
import type { Escalation, EscalationLevel, NewTicketInput, Priority, Ticket } from './types'

const PRIORIDAD: Record<Incident['priority'], Priority> = {
  P1: 'urgente',
  P2: 'alta',
  P3: 'media',
  P4: 'baja',
}

/** Estados que la tabla muestra como «cerrado» (ya no admiten escalar ni cerrar). */
const ESTADOS_CERRADOS: IncidentStatus[] = ['resuelto', 'cerrado', 'rechazado', 'cancelado']

/**
 * El nivel de escalamiento se guarda en `assignment_group`: escalar reasigna el incidente al
 * grupo del nivel siguiente. Cualquier otro grupo (o ninguno) cuenta como Nivel 1.
 */
export const GRUPO_NIVEL: Record<EscalationLevel, string> = {
  1: 'nivel-1',
  2: 'nivel-2',
  3: 'nivel-3',
}

function nivelDe(grupo?: string): EscalationLevel {
  if (grupo === GRUPO_NIVEL[3]) return 3
  if (grupo === GRUPO_NIVEL[2]) return 2
  return 1
}

/**
 * El contrato no tiene canal, nombre del solicitante ni evidencia: se usan valores por defecto
 * (el nombre visible es `reported_by`). La prioridad la calcula el servicio con impacto × urgencia.
 */
export function incidenteATicket(inc: Incident): Ticket {
  const estadoItil = inc.status ?? 'nuevo'
  const cerrado = ESTADOS_CERRADOS.includes(estadoItil)
  return {
    id: inc.code || String(inc.id),
    apiId: inc.id,
    estadoItil,
    assignedTo: inc.assigned_to || undefined,
    affectedService: inc.affected_service || undefined,
    problemId: inc.problem_id || undefined,
    slaDueAt: inc.sla_due_at ?? null,
    responseStatus: inc.response_status,
    createdAt: inc.created_at,
    requesterId: inc.reported_by,
    requesterName: inc.reported_by || 'Sin nombre',
    channel: 'email',
    description: inc.description || inc.title,
    urgency: inc.urgency,
    priority: PRIORIDAD[inc.priority] ?? 'media',
    impact: inc.impact,
    status: cerrado ? 'cerrado' : 'abierto',
    level: inc.support_level ?? nivelDe(inc.assignment_group),
    closedAt: cerrado ? (inc.closed_at ?? inc.resolved_at ?? inc.updated_at) : undefined,
  }
}

/** Escalamiento del servicio (`/escalations/`) en la forma de la vista. */
export function escalamientoAAviso(esc: IncidentEscalation): Escalation {
  return {
    id: `ESC-${esc.id}`,
    apiId: esc.id,
    ticketId: esc.incident_code,
    level: (esc.level > 1 ? esc.level : 2) as Escalation['level'],
    escalatedAt: esc.escalated_at,
    calledAt: esc.called_at ?? undefined,
    automatic: esc.automatic,
  }
}

/**
 * Escalamientos reales de los incidentes abiertos. Si el servicio aún no expone `/escalations/`
 * (versión anterior a la v1), se deducen del nivel de cada incidente como antes.
 */
async function cargarEscalamientos(
  incidentes: Incident[],
  tickets: Ticket[],
): Promise<Escalation[]> {
  try {
    const abiertos = new Set(tickets.filter((t) => t.status === 'abierto').map((t) => t.id))
    const avisos: Escalation[] = []
    for (let page = 1; page <= MAX_PAGINAS; page++) {
      const pagina = await listarEscalamientos({ page })
      avisos.push(...pagina.results.map(escalamientoAAviso))
      if (!pagina.next) break
    }
    return avisos.filter((aviso) => abiertos.has(aviso.ticketId))
  } catch {
    return avisosDeEscalamiento(incidentes, tickets)
  }
}

/** Avisos de llamada deducidos del nivel de los incidentes abiertos (servicio sin v1). */
function avisosDeEscalamiento(incidentes: Incident[], tickets: Ticket[]): Escalation[] {
  return tickets.flatMap((ticket, indice): Escalation[] =>
    ticket.status === 'abierto' && ticket.level > 1
      ? [
          {
            id: `ESC-${ticket.id}-${ticket.level}`,
            ticketId: ticket.id,
            level: ticket.level as Escalation['level'],
            escalatedAt: incidentes[indice].updated_at,
          },
        ]
      : [],
  )
}

/** Tope de páginas por carga (50 incidentes cada una): evita un ciclo si `next` nunca termina. */
export const MAX_PAGINAS = 20

/**
 * GET /incidents/ recorriendo todas las páginas (`?page=N`) mientras haya `next`.
 * El servicio ya las entrega ordenadas: P1 primero y luego del más reciente al más antiguo.
 */
export async function cargarIncidentes(): Promise<{
  tickets: Ticket[]
  escalations: Escalation[]
}> {
  const incidentes: Incident[] = []
  for (let page = 1; page <= MAX_PAGINAS; page++) {
    const pagina = await listarIncidentes({ page })
    incidentes.push(...pagina.results)
    if (!pagina.next) break
  }
  const tickets = incidentes.map(incidenteATicket)
  return { tickets, escalations: await cargarEscalamientos(incidentes, tickets) }
}

/** POST /incidents/: el servicio asigna el código, el estado «nuevo» y la prioridad. */
export async function registrarIncidente(input: NewTicketInput): Promise<Ticket> {
  const creado = await crearIncidente({
    title: input.description.slice(0, 200),
    description: input.description,
    impact: input.impact,
    urgency: input.urgency,
    reported_by: input.requesterId,
    assignment_group: GRUPO_NIVEL[1],
    ...(input.affectedService?.trim() && { affected_service: input.affectedService.trim() }),
  })
  // Lo que el contrato aún no guarda se conserva en pantalla durante la sesión.
  return {
    ...incidenteATicket(creado),
    requesterName: input.requesterName,
    channel: input.channel,
    evidenceName: input.evidenceName,
  }
}

/**
 * PATCH /incidents/{id}/: reasigna el incidente al grupo del nivel siguiente. El servicio sube
 * `support_level` y registra el escalamiento; aquí se lee para tener su `id` real.
 */
export async function escalarIncidente(
  ticket: Ticket,
): Promise<{ ticket: Ticket; escalation?: Escalation }> {
  const nivel = (ticket.level + 1) as EscalationLevel
  const actualizado = conservarDatosDeSesion(
    ticket,
    incidenteATicket(
      await actualizarIncidente(ticket.apiId, { assignment_group: GRUPO_NIVEL[nivel] }),
    ),
  )
  try {
    const { results } = await listarEscalamientos({ incident: ticket.apiId, pending: true })
    const registrado = results.find((esc) => esc.level === actualizado.level) ?? results[0]
    return { ticket: actualizado, escalation: registrado && escalamientoAAviso(registrado) }
  } catch {
    return { ticket: actualizado }
  }
}

/** Nivel a partir del cual un incidente sin resolver se registra como problema. */
export const NIVEL_PROBLEMA: EscalationLevel = 3

const PRIORIDAD_PROBLEMA: Record<Priority, PrioridadProblema> = {
  urgente: 'critica',
  alta: 'alta',
  media: 'media',
  baja: 'baja',
}

/**
 * Incidencias → Problemas al llegar al último nivel: crea el problema (`POST /problemas/`),
 * le vincula el incidente (`POST /problemas/{id}/incidentes/`) y guarda su `problem_id`.
 * Usa el JWT de quien escala: Problemas exige `tickets:escalar`, el mismo permiso de escalar.
 */
export async function registrarComoProblema(ticket: Ticket): Promise<Ticket> {
  const problema = await crearProblema({
    titulo: `${ticket.id} · ${ticket.description}`.slice(0, 200),
    descripcion:
      `Incidente ${ticket.id} escalado a Nivel ${ticket.level} sin resolver: ` +
      `se investiga la causa raíz.\n\n${ticket.description}`,
    prioridad: PRIORIDAD_PROBLEMA[ticket.priority],
    origen: 'manual',
  })
  await vincularIncidenteProblema(problema.id, String(ticket.apiId))
  const actualizado = await actualizarIncidente(ticket.apiId, { problem_id: String(problema.id) })
  return conservarDatosDeSesion(ticket, incidenteATicket(actualizado))
}

/** POST /escalations/{id}/mark-called/. Sin `apiId` (servicio sin v1) solo queda en pantalla. */
export async function registrarLlamada(aviso: Escalation): Promise<Escalation> {
  if (aviso.apiId === undefined) return { ...aviso, calledAt: new Date().toISOString() }
  return escalamientoAAviso(await marcarLlamada(aviso.apiId))
}

/**
 * Pasos para cerrar según las transiciones del servicio (services/incidents/incidents/models.py):
 * un incidente se resuelve y luego se cierra; si aún no tenía agente, se asigna a quien lo cierra.
 */
const RUTA_CIERRE: Partial<Record<IncidentStatus, IncidentStatus[]>> = {
  nuevo: ['asignado', 'en_proceso', 'resuelto', 'cerrado'],
  asignado: ['en_proceso', 'resuelto', 'cerrado'],
  reabierto: ['en_proceso', 'resuelto', 'cerrado'],
  en_espera: ['en_proceso', 'resuelto', 'cerrado'],
  en_proceso: ['resuelto', 'cerrado'],
  resuelto: ['cerrado'],
}

/** PATCH /incidents/{id}/ las veces necesarias hasta dejarlo en «cerrado». */
export async function cerrarIncidente(ticket: Ticket, agenteId?: string): Promise<Ticket> {
  const pasos = RUTA_CIERRE[ticket.estadoItil] ?? []
  let actual = ticket
  for (const estado of pasos) {
    const cambios: IncidentPatchInput = { status: estado }
    if (estado === 'asignado') {
      const agente = ticket.assignedTo ?? agenteId
      if (!agente) {
        throw new Error('Para cerrar el incidente hace falta un agente asignado.')
      }
      cambios.assigned_to = agente
    }
    actual = conservarDatosDeSesion(
      ticket,
      incidenteATicket(await actualizarIncidente(ticket.apiId, cambios)),
    )
  }
  return actual
}

function conservarDatosDeSesion(anterior: Ticket, nuevo: Ticket): Ticket {
  return {
    ...nuevo,
    requesterName: anterior.requesterName,
    channel: anterior.channel,
    evidenceName: anterior.evidenceName,
  }
}
