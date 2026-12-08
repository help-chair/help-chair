import { useEffect, useState } from 'react'
import { Info, Inbox, Plus, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { cn } from '@/lib/utils'
import { CALL_TARGET, computeMetrics } from './data'
import { EscalationPanel } from './EscalationPanel'
import { MetricsRow } from './MetricsRow'
import { NewTicketModal } from './NewTicketModal'
import { TicketTable } from './TicketTable'
import type { Escalation, NewTicketInput } from './types'
import { useNow, useTickets } from './useTickets'

interface IncidentsPageProps {
  /** ID del agente de la sesión: se asigna como responsable al cerrar un incidente sin agente. */
  agenteId?: string
  /** Código de incidente a resaltar al llegar desde Eventos o Problemas. */
  initialHighlightId?: string | null
  /** Navega al detalle de un problema vinculado en Gestión de Problemas. */
  onOpenProblem?: (problemId: number) => void
}

/**
 * Módulo de Incidencias (Equipo 4 · Incident Management), según el diseño en Figma
 * (frontend/docs/incidents/). Lee y modifica los incidentes en services/incidents
 * (contracts/incidents/openapi.yaml).
 */
export function IncidentsPage({
  agenteId,
  initialHighlightId = null,
  onOpenProblem,
}: IncidentsPageProps) {
  const { tickets, escalations, carga, errorCarga, recargar, escalate, close, create, markCalled } =
    useTickets()
  const now = useNow()
  const [modalOpen, setModalOpen] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const [highlightId, setHighlightId] = useState<string | null>(initialHighlightId)
  const [busyId, setBusyId] = useState<string | null>(null)

  useEffect(() => {
    if (initialHighlightId) setHighlightId(initialHighlightId)
  }, [initialHighlightId])

  async function handleEscalate(ticketId: string) {
    setBusyId(ticketId)
    const resultado = await escalate(ticketId)
    setBusyId(null)
    if (!resultado.ok) {
      setNotice(`No se pudo escalar ${ticketId}: ${resultado.detalle}`)
      return
    }
    const { nivel, problema, errorProblema } = resultado.valor
    let aviso = `${ticketId} escaló a Nivel ${nivel}: Incidentes debe llamar ${CALL_TARGET[nivel as Escalation['level']]}.`
    if (problema) aviso += ` Se registró en Problemas como el problema #${problema}.`
    if (errorProblema) aviso += ` No se pudo registrar en Problemas: ${errorProblema}`
    setNotice(aviso)
  }

  async function handleClose(ticketId: string) {
    setBusyId(ticketId)
    const resultado = await close(ticketId, agenteId)
    setBusyId(null)
    if (!resultado.ok) {
      setNotice(`No se pudo cerrar ${ticketId}: ${resultado.detalle}`)
      return
    }
    setNotice(
      resultado.valor > 0
        ? `${ticketId} quedó cerrado y se retiraron sus avisos de llamada pendientes.`
        : `${ticketId} quedó cerrado.`,
    )
  }

  async function handleMarkCalled(escalation: Escalation) {
    const resultado = await markCalled(escalation)
    setNotice(
      resultado.ok
        ? `Se registró la llamada por ${escalation.ticketId} (Nivel ${escalation.level}).`
        : resultado.detalle,
    )
  }

  async function handleCreate(input: NewTicketInput): Promise<string | null> {
    const resultado = await create(input)
    if (!resultado.ok) return resultado.detalle
    setModalOpen(false)
    setHighlightId(resultado.valor)
    setNotice(`Ticket ${resultado.valor} creado. Aparece al inicio de la tabla.`)
    return null
  }

  return (
    // `relative` mantiene los controles sr-only (posición absoluta) dentro del área con scroll.
    <div className="relative space-y-6">
      <section
        aria-labelledby="incidentes-titulo"
        className="flex flex-col gap-4 rounded-xl bg-gradient-to-r from-indigo-700 via-indigo-800 to-slate-900 p-6 text-white shadow-sm md:flex-row md:items-center md:justify-between"
      >
        <div className="max-w-3xl space-y-1">
          <h3 id="incidentes-titulo" className="text-xl font-bold">
            Gestión de Incidentes
          </h3>
          <p className="text-sm text-indigo-100">
            Revisa los tickets abiertos y cerrados, su categorización por urgencia, prioridad e
            impacto, y el nivel de escalamiento. Si un nivel no puede resolverlo, Incidentes recibe
            un aviso para llamar a un cargo mayor.
          </p>
        </div>
        <Button
          variant="outline"
          className="shrink-0 border-white/30 bg-white/10 text-white hover:bg-white/20"
          onClick={() => setModalOpen(true)}
        >
          <Plus size={16} aria-hidden="true" />
          Nuevo ticket
        </Button>
      </section>

      {/* Región viva siempre presente para que los lectores de pantalla anuncien cada acción. */}
      <div role="status" className={cn(!notice && 'sr-only')}>
        {notice && (
          <div className="flex items-start gap-3 rounded-lg border border-blue-200 bg-blue-50 p-4 text-sm text-blue-700">
            <Info size={16} aria-hidden="true" className="mt-0.5 shrink-0" />
            <p className="flex-1">{notice}</p>
            <button
              type="button"
              aria-label="Cerrar aviso"
              onClick={() => setNotice(null)}
              className="rounded p-0.5 hover:bg-blue-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <X size={16} aria-hidden="true" />
            </button>
          </div>
        )}
      </div>

      {carga === 'cargando' && (
        <div
          role="status"
          className="rounded-xl border border-border bg-white p-8 text-center text-sm text-slate-600"
        >
          Cargando incidentes…
        </div>
      )}

      {carga === 'error' && (
        <div
          role="alert"
          className="rounded-xl border border-red-200 bg-red-50 p-6 text-sm text-red-700"
        >
          <p className="font-semibold">No se pudieron cargar los incidentes.</p>
          <p className="mt-1 text-xs text-red-700">{errorCarga}</p>
          <Button size="sm" variant="outline" className="mt-3" onClick={recargar}>
            Reintentar
          </Button>
        </div>
      )}

      {carga === 'lista' && tickets.length === 0 && (
        <Card className="flex flex-col items-center justify-center p-8 text-center">
          <Inbox size={40} aria-hidden="true" className="mb-2 text-slate-400" />
          <h4 className="text-base font-semibold text-slate-800">
            Aún no hay incidentes registrados
          </h4>
          <p className="mb-4 text-sm text-slate-600">
            Cuando un servicio falle, registra el incidente para darle seguimiento.
          </p>
          <Button onClick={() => setModalOpen(true)}>
            <Plus size={16} aria-hidden="true" />
            Registrar el primer incidente
          </Button>
        </Card>
      )}

      {carga === 'lista' && tickets.length > 0 && (
        <>
          <MetricsRow metrics={computeMetrics(tickets, now)} />
          <TicketTable
            tickets={tickets}
            highlightId={highlightId}
            busyId={busyId}
            now={now}
            onEscalate={(ticketId) => void handleEscalate(ticketId)}
            onClose={(ticketId) => void handleClose(ticketId)}
            onOpenProblem={onOpenProblem}
          />
          <EscalationPanel
            escalations={escalations}
            now={now}
            onMarkCalled={(escalation) => void handleMarkCalled(escalation)}
          />
        </>
      )}
      <NewTicketModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        onCreate={handleCreate}
      />
    </div>
  )
}
