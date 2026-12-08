import { useState } from 'react'
import {
  CheckCircle2,
  ChevronsUp,
  Clock,
  Mail,
  Paperclip,
  Phone,
  Server,
  Timer,
  UserRound,
} from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Select } from '@/components/ui/form'
import { ESCRITORIO, useMediaQuery } from '@/lib/useMediaQuery'
import { cn } from '@/lib/utils'
import {
  CHANNEL_LABEL,
  ESTADO_ITIL_LABEL,
  IMPACT_OPTIONS,
  LEVEL_TONE,
  PRIORITY_OPTIONS,
  TONE_DOT,
  URGENCY_OPTIONS,
  findOption,
  formatDateTime,
  formatTime,
  type Option,
} from './data'
import type { EscalationLevel, Priority, Ticket, TicketStatus } from './types'

interface TicketTableProps {
  tickets: Ticket[]
  /** Ticket recién creado, para resaltarlo. */
  highlightId: string | null
  /** Ticket con una acción en curso: sus botones se desactivan hasta que responda el servicio. */
  busyId?: string | null
  /** Hora actual (ms), para marcar el SLA vencido. */
  now?: number
  onEscalate: (ticketId: string) => void
  onClose: (ticketId: string) => void
  onOpenProblem?: (problemId: number) => void
}

/** Lo que cada vista necesita para pintar las acciones y el SLA. */
interface AccionesProps {
  ticket: Ticket
  busyId: string | null
  onEscalate: (ticketId: string) => void
  onClose: (ticketId: string) => void
}

const COLUMNS = [
  'ID / Hora',
  'Solicitante',
  'Canal',
  'Descripción de la falla',
  'Urgencia',
  'Prioridad',
  'Impacto',
  'Estado',
  'Nivel',
  'Acción',
]

/**
 * Primera y última columna fijas al desplazar la tabla en horizontal (escritorio de 1024 a
 * 1439 px): el ID y las acciones siempre quedan a la vista. La línea interior marca el borde.
 */
const FIJA_IZQUIERDA = 'sticky left-0 z-10 shadow-[inset_-1px_0_0_theme(colors.slate.200)]'
const FIJA_DERECHA = 'sticky right-0 z-10 shadow-[inset_1px_0_0_theme(colors.slate.200)]'

function CategoryBadge<T extends string>({ options, value }: { options: Option<T>[]; value: T }) {
  const option = findOption(options, value)
  return (
    <Badge variant={option.variant} className="whitespace-nowrap">
      {option.label}
    </Badge>
  )
}

/** Abierto: azul; resuelto o cerrado: verde; rechazado o cancelado: gris. */
function tonoEstado(ticket: Ticket): keyof typeof TONE_DOT {
  if (ticket.status === 'abierto') return 'info'
  return ticket.estadoItil === 'rechazado' || ticket.estadoItil === 'cancelado'
    ? 'default'
    : 'success'
}

function LevelIndicator({ level }: { level: EscalationLevel }) {
  return (
    <div className="space-y-1">
      <p className="whitespace-nowrap text-xs font-medium text-slate-700">Nivel {level}</p>
      <div className="flex gap-0.5" aria-hidden="true">
        {[1, 2, 3].map((step) => (
          <span
            key={step}
            className={cn(
              'h-1 w-4 rounded-full',
              step <= level ? LEVEL_TONE[level] : 'bg-slate-200',
            )}
          />
        ))}
      </div>
    </div>
  )
}

/** Estado ITIL real del servicio (el punto indica si sigue abierto) y, si aplica, su SLA. */
function EstadoIncidente({
  ticket,
  now,
  onOpenProblem,
}: {
  ticket: Ticket
  now: number
  onOpenProblem?: (problemId: number) => void
}) {
  const numProblema = ticket.problemId ? Number(ticket.problemId) : NaN
  const puedeAbrirProblema = Boolean(onOpenProblem && !Number.isNaN(numProblema))
  return (
    <>
      <Badge variant="outline" className="whitespace-nowrap bg-white text-slate-700">
        <span
          className={cn('h-1.5 w-1.5 rounded-full', TONE_DOT[tonoEstado(ticket)])}
          aria-hidden="true"
        />
        {ESTADO_ITIL_LABEL[ticket.estadoItil]}
      </Badge>
      {ticket.status === 'abierto' && ticket.slaDueAt && (
        <SlaLabel venceEn={ticket.slaDueAt} now={now} />
      )}
      {ticket.status === 'abierto' && ticket.responseStatus === 'vencida' && (
        <Badge
          variant="warning"
          className="whitespace-nowrap"
          title="Nadie ha atendido el incidente dentro del SLA de atención"
        >
          Atención vencida
        </Badge>
      )}
      {ticket.problemId &&
        (puedeAbrirProblema ? (
          <button
            type="button"
            onClick={() => onOpenProblem!(numProblema)}
            title="Abrir problema vinculado en Gestión de Problemas"
            className="inline-flex rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <Badge
              variant="outline"
              className="whitespace-nowrap border-indigo-200 bg-indigo-50/70 text-indigo-800 hover:bg-indigo-100"
            >
              Problema #{ticket.problemId}
            </Badge>
          </button>
        ) : (
          <Badge variant="outline" className="whitespace-nowrap" title="Registrado en Problemas">
            Problema #{ticket.problemId}
          </Badge>
        ))}
    </>
  )
}

function AsignadoA({ agente }: { agente?: string }) {
  if (!agente) return null
  return (
    <p
      className="mt-1 flex max-w-[6rem] items-center gap-1 text-xs text-slate-600"
      title={`Asignado a ${agente}`}
    >
      <UserRound size={12} aria-hidden="true" className="shrink-0" />
      <span className="sr-only">Asignado a </span>
      <span className="truncate">{agente}</span>
    </p>
  )
}

/** Servicio afectado y marca de evidencia, debajo de la descripción. */
function DetalleDescripcion({ ticket }: { ticket: Ticket }) {
  return (
    <>
      {ticket.affectedService && (
        <p className="mt-1 inline-flex items-center gap-1 text-xs text-slate-600">
          <Server size={12} aria-hidden="true" />
          Servicio: {ticket.affectedService}
        </p>
      )}
      {ticket.evidenceName && (
        <p
          className="mt-1 inline-flex items-center gap-1 text-xs text-slate-600"
          title={ticket.evidenceName}
        >
          <Paperclip size={12} aria-hidden="true" />
          Evidencia adjunta
        </p>
      )}
    </>
  )
}

/** Escalar y Cerrar si el caso sigue abierto; «Resuelto» si ya no. */
function Acciones({ ticket, busyId, onEscalate, onClose }: AccionesProps) {
  if (ticket.status !== 'abierto') {
    return (
      <span className="inline-flex items-center gap-1 whitespace-nowrap text-xs font-medium text-emerald-700">
        <CheckCircle2 size={16} aria-hidden="true" />
        Resuelto
      </span>
    )
  }
  return (
    <div className="flex items-center gap-2">
      {ticket.level < 3 ? (
        <Button
          size="sm"
          variant="outline"
          className="border-red-200 text-red-700 hover:bg-red-50"
          aria-label={`Escalar ${ticket.id}`}
          disabled={busyId === ticket.id}
          onClick={() => onEscalate(ticket.id)}
        >
          <ChevronsUp size={16} aria-hidden="true" />
          Escalar
        </Button>
      ) : (
        <Button size="sm" variant="outline" disabled title="El caso ya está en el nivel más alto">
          Nivel máx.
        </Button>
      )}
      <Button
        size="sm"
        variant="outline"
        aria-label={`Cerrar ${ticket.id}`}
        disabled={busyId === ticket.id}
        onClick={() => onClose(ticket.id)}
      >
        Cerrar
      </Button>
    </div>
  )
}

/**
 * «Tickets de incidentes recientes» con filtros por estado y prioridad. En escritorio (≥ 1024 px)
 * es una tabla; en móvil y tablet, una lista de tarjetas con los mismos datos y acciones.
 */
export function TicketTable({
  tickets,
  highlightId,
  busyId = null,
  now = Date.now(),
  onEscalate,
  onClose,
  onOpenProblem,
}: TicketTableProps) {
  const [status, setStatus] = useState<TicketStatus | 'todos'>('todos')
  const [priority, setPriority] = useState<Priority | 'todas'>('todas')
  const escritorio = useMediaQuery(ESCRITORIO)

  const visible = tickets.filter(
    (ticket) =>
      (status === 'todos' || ticket.status === status) &&
      (priority === 'todas' || ticket.priority === priority),
  )
  const acciones = { busyId, onEscalate, onClose }

  return (
    <Card className="overflow-hidden">
      <CardHeader className="flex-row flex-wrap items-start justify-between gap-3 space-y-0">
        <div className="space-y-1.5">
          <CardTitle className="text-base">Tickets de incidentes recientes</CardTitle>
          <CardDescription>
            Categorización, estado y nivel de escalamiento de cada caso
          </CardDescription>
        </div>
        <div className="grid w-full grid-cols-1 gap-2 sm:flex sm:w-auto sm:flex-wrap">
          <Select
            aria-label="Filtrar por estado"
            value={status}
            className="h-8 text-xs sm:w-44"
            onChange={(event) => setStatus(event.target.value as TicketStatus | 'todos')}
          >
            <option value="todos">Estado: todos</option>
            <option value="abierto">Estado: abiertos</option>
            <option value="cerrado">Estado: cerrados</option>
          </Select>
          <Select
            aria-label="Filtrar por prioridad"
            value={priority}
            className="h-8 text-xs sm:w-44"
            onChange={(event) => setPriority(event.target.value as Priority | 'todas')}
          >
            <option value="todas">Prioridad: todas</option>
            {PRIORITY_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                Prioridad: {option.label.toLowerCase()}
              </option>
            ))}
          </Select>
        </div>
      </CardHeader>

      {/* Al filtrar, los lectores de pantalla anuncian cuántos casos quedan (WCAG 4.1.3). */}
      <p className="sr-only" aria-live="polite">
        {`Mostrando ${visible.length} de ${tickets.length} incidentes`}
      </p>

      {visible.length === 0 ? (
        <p className="border-t border-border px-4 py-10 text-center text-sm text-slate-600">
          No hay tickets con estos filtros.
        </p>
      ) : escritorio ? (
        <div className="overflow-x-auto overscroll-x-contain scroll-smooth">
          <table className="w-full min-w-[64rem] text-left text-sm">
            <caption className="sr-only">Tickets de incidentes recientes</caption>
            <thead className="bg-slate-50 text-xs font-semibold uppercase text-slate-600">
              <tr>
                {COLUMNS.map((column, i) => (
                  <th
                    key={column}
                    scope="col"
                    className={cn(
                      'whitespace-nowrap bg-slate-50 px-3 py-3',
                      i === 0 && FIJA_IZQUIERDA,
                      i === COLUMNS.length - 1 && FIJA_DERECHA,
                    )}
                  >
                    {column}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {visible.map((ticket) => {
                const ChannelIcon = ticket.channel === 'email' ? Mail : Phone
                return (
                  <tr
                    key={ticket.id}
                    className={cn(
                      'align-top',
                      // Fondo opaco: las columnas fijas lo heredan y tapan lo que pasa debajo.
                      ticket.id === highlightId ? 'bg-indigo-50' : 'bg-white',
                    )}
                  >
                    <td className={cn('bg-inherit px-3 py-3', FIJA_IZQUIERDA)}>
                      <p className="whitespace-nowrap font-mono text-xs font-bold text-slate-900">
                        {ticket.id}
                      </p>
                      <p className="mt-1 flex items-center gap-1 text-xs text-slate-600">
                        <Clock size={12} aria-hidden="true" />
                        <time dateTime={ticket.createdAt}>{formatTime(ticket.createdAt)}</time>
                      </p>
                    </td>
                    <td className="px-3 py-3">
                      <p className="whitespace-nowrap font-medium text-slate-800">
                        {ticket.requesterName}
                      </p>
                      <p className="text-xs text-slate-600">{ticket.requesterId}</p>
                    </td>
                    <td className="px-3 py-3">
                      <span className="inline-flex items-center gap-1.5 whitespace-nowrap text-slate-600">
                        <ChannelIcon size={16} aria-hidden="true" />
                        {CHANNEL_LABEL[ticket.channel]}
                      </span>
                    </td>
                    <td className="max-w-xs px-3 py-3">
                      <p className="text-slate-700">{ticket.description}</p>
                      <DetalleDescripcion ticket={ticket} />
                    </td>
                    <td className="px-3 py-3">
                      <CategoryBadge options={URGENCY_OPTIONS} value={ticket.urgency} />
                    </td>
                    <td className="px-3 py-3">
                      <CategoryBadge options={PRIORITY_OPTIONS} value={ticket.priority} />
                    </td>
                    <td className="px-3 py-3">
                      <CategoryBadge options={IMPACT_OPTIONS} value={ticket.impact} />
                    </td>
                    <td className="px-3 py-3">
                      <EstadoIncidente ticket={ticket} now={now} onOpenProblem={onOpenProblem} />
                    </td>
                    <td className="px-3 py-3">
                      <LevelIndicator level={ticket.level} />
                      <AsignadoA agente={ticket.assignedTo} />
                    </td>
                    <td className={cn('bg-inherit px-3 py-3', FIJA_DERECHA)}>
                      <Acciones ticket={ticket} {...acciones} />
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <ul aria-label="Incidentes" className="divide-y divide-border border-t border-border">
          {visible.map((ticket) => (
            <TarjetaIncidente
              key={ticket.id}
              ticket={ticket}
              resaltado={ticket.id === highlightId}
              now={now}
              onOpenProblem={onOpenProblem}
              {...acciones}
            />
          ))}
        </ul>
      )}
    </Card>
  )
}

/** Un incidente en móvil y tablet: lo mismo que el renglón de la tabla, acomodado en vertical. */
function TarjetaIncidente({
  ticket,
  resaltado,
  now,
  onOpenProblem,
  ...acciones
}: AccionesProps & {
  resaltado: boolean
  now: number
  onOpenProblem?: (problemId: number) => void
}) {
  const ChannelIcon = ticket.channel === 'email' ? Mail : Phone
  return (
    <li className={cn('space-y-3 p-4', resaltado && 'bg-indigo-50')}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="font-mono text-xs font-bold text-slate-900">{ticket.id}</p>
          <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-600">
            <span className="inline-flex items-center gap-1">
              <Clock size={12} aria-hidden="true" />
              <time dateTime={ticket.createdAt}>{formatTime(ticket.createdAt)}</time>
            </span>
            <span className="inline-flex items-center gap-1">
              <ChannelIcon size={12} aria-hidden="true" />
              {CHANNEL_LABEL[ticket.channel]}
            </span>
          </p>
        </div>
        <div className="flex shrink-0 flex-col items-end">
          <EstadoIncidente ticket={ticket} now={now} onOpenProblem={onOpenProblem} />
        </div>
      </div>

      <div>
        <p className="text-sm text-slate-800">{ticket.description}</p>
        <DetalleDescripcion ticket={ticket} />
      </div>

      <dl className="grid grid-cols-3 gap-2">
        {(
          [
            ['Urgencia', URGENCY_OPTIONS, ticket.urgency],
            ['Prioridad', PRIORITY_OPTIONS, ticket.priority],
            ['Impacto', IMPACT_OPTIONS, ticket.impact],
          ] as const
        ).map(([etiqueta, opciones, valor]) => (
          <div key={etiqueta} className="min-w-0 space-y-1">
            <dt className="text-xs text-slate-600">{etiqueta}</dt>
            <dd>
              <CategoryBadge options={opciones as Option<string>[]} value={valor} />
            </dd>
          </div>
        ))}
      </dl>

      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="text-xs text-slate-600">
          <p className="font-medium text-slate-800">{ticket.requesterName}</p>
          <p>{ticket.requesterId}</p>
        </div>
        <div className="flex flex-col items-end">
          <LevelIndicator level={ticket.level} />
          <AsignadoA agente={ticket.assignedTo} />
        </div>
      </div>

      <Acciones ticket={ticket} {...acciones} />
    </li>
  )
}

/**
 * Vencimiento del SLA (`sla_due_at`) del caso abierto: «Vence 18:45» o, si ya pasó, «Venció 17:55»
 * en rojo. Si no es de hoy, agrega el día. Texto corto para no ensanchar la tabla.
 */
function SlaLabel({ venceEn, now }: { venceEn: string; now: number }) {
  const vencido = Date.parse(venceEn) < now
  const mismoDia = new Date(venceEn).toDateString() === new Date(now).toDateString()
  const cuando = mismoDia ? formatTime(venceEn) : formatDateTime(venceEn)
  return (
    <p
      title={`SLA: ${vencido ? 'venció' : 'vence'} el ${formatDateTime(venceEn)}`}
      className={cn(
        'mt-1 flex items-center gap-1 whitespace-nowrap text-xs',
        vencido ? 'font-medium text-red-700' : 'text-slate-600',
      )}
    >
      <Timer size={12} aria-hidden="true" />
      <span className="sr-only">SLA: </span>
      {vencido ? 'Venció' : 'Vence'} <time dateTime={venceEn}>{cuando}</time>
    </p>
  )
}
