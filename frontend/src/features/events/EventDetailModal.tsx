import { useCallback, useEffect, useId, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import {
  ArrowUpRight,
  BookOpen,
  CheckCircle2,
  Flame,
  History,
  Inbox,
  ShieldAlert,
  SlidersHorizontal,
  X,
  XCircle,
} from 'lucide-react'
import { mensajeDeError } from '@/api/client'
import {
  actualizarEvento,
  listarHistorialEvento,
  obtenerTransicionesPermitidas,
  responderEncuestaKb,
  transicionarEvento,
} from '@/api/events'
import {
  crearIncidente,
  type Impact as IncidentImpact,
  type Urgency as IncidentUrgency,
} from '@/api/incidents'
import { crearProblema } from '@/api/problems'
import { crearPeticion, listarServicios as listarServiciosPeticiones } from '@/api/requests'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Field, Input, Select } from '@/components/ui/form'
import { cargarDetalleEvento } from './api'
import {
  ACTOR_LABEL,
  CAMBIO_HISTORIAL_LABEL,
  CATEGORIA_LABEL,
  CIERRE_LABEL,
  DESTINO_LABEL,
  ESTADO_LABEL,
  IMPACTO_URGENCIA_LABEL,
  IMPORTANCIA_SERVICIO_LABEL,
  KB_RESPUESTA_LABEL,
  TIPO_BADGE,
  TIPO_LABEL,
  fechaHora,
} from './data'
import type {
  ClosureCode,
  EventCategory,
  EventDetail,
  EventHistoryEntry,
  EventState,
  EventUpdate,
  Impact,
  Urgency,
} from './types'

interface EventDetailModalProps {
  eventId: string
  onClose: () => void
  /** Habilita acciones de triage (`PATCH /events/{id}`) y transiciones (`POST /transitions`). */
  puedeGestionar?: boolean
  /** `sub` del usuario autenticado para permitir responder la encuesta KB si reportó el evento. */
  usuarioId?: string
  /** Se invoca tras mutar el evento (triage, transición o encuesta KB) para refrescar el listado. */
  onActualizado?: () => void
  onOpenIncident?: (incidentCode: string) => void
  onOpenProblem?: (problemId: number) => void
  onOpenRequests?: () => void
}

const CATEGORIAS = Object.keys(CATEGORIA_LABEL) as EventCategory[]
const IMPACTOS: Impact[] = ['HIGH', 'MEDIUM', 'LOW']
const CODIGOS_CIERRE = Object.keys(CIERRE_LABEL) as ClosureCode[]

function mapearImpactoIncidente(impacto: Impact | null): IncidentImpact {
  if (impacto === 'HIGH') return 'alto'
  if (impacto === 'LOW') return 'bajo'
  return 'medio'
}

function mapearUrgenciaIncidente(urgencia: Urgency | null): IncidentUrgency {
  if (urgencia === 'HIGH') return 'alta'
  if (urgencia === 'LOW') return 'baja'
  return 'media'
}

function mapearPrioridadProblema(
  prioridad: EventDetail['priority'],
  tipo: EventDetail['event_type'],
): 'critica' | 'alta' | 'media' | 'baja' {
  if (prioridad === 'P1') return 'critica'
  if (prioridad === 'P2' || tipo === 'EXCEPTION') return 'alta'
  if (prioridad === 'P4') return 'baja'
  return 'media'
}

type DestinoDerivado =
  | { tipo: 'incident'; codigo: string }
  | { tipo: 'problem'; id: number; etiqueta: string }
  | { tipo: 'request'; folio: string }

export function EventDetailModal({
  eventId,
  onClose,
  puedeGestionar = false,
  usuarioId,
  onActualizado,
  onOpenIncident,
  onOpenProblem,
  onOpenRequests,
}: EventDetailModalProps) {
  const [detalle, setDetalle] = useState<EventDetail | null>(null)
  const [cargando, setCargando] = useState(true)
  const [error, setError] = useState('')
  const [historial, setHistorial] = useState<EventHistoryEntry[]>([])
  const [transicionesPermitidas, setTransicionesPermitidas] = useState<EventState[]>([])

  // Formulario de triage (PATCH /events/{id})
  const [categoria, setCategoria] = useState<EventCategory>('GENERAL')
  const [impacto, setImpacto] = useState<Impact | ''>('')
  const [urgencia, setUrgencia] = useState<Urgency | ''>('')
  const [asignadoA, setAsignadoA] = useState('')
  const [grupoAsignado, setGrupoAsignado] = useState('')
  const [notaTriage, setNotaTriage] = useState('')
  const [guardandoTriage, setGuardandoTriage] = useState(false)

  // Formulario de transición (POST /events/{id}/transitions)
  const [estadoDestino, setEstadoDestino] = useState<EventState | ''>('')
  const [motivoTransicion, setMotivoTransicion] = useState('')
  const [codigoCierre, setCodigoCierre] = useState<ClosureCode | ''>('')
  const [aplicandoTransicion, setAplicandoTransicion] = useState(false)

  // Encuesta KB (POST /events/{id}/kb-survey)
  const [enviandoEncuesta, setEnviandoEncuesta] = useState(false)

  // Escalamiento / derivación directa hacia Incidencias, Problemas o Peticiones
  const [derivandoA, setDerivandoA] = useState<'incident' | 'problem' | 'request' | null>(null)
  const [destinoDerivado, setDestinoDerivado] = useState<DestinoDerivado | null>(null)

  // Mensajes de acción
  const [mensajeExito, setMensajeExito] = useState('')
  const [errorAccion, setErrorAccion] = useState('')

  const dialogRef = useRef<HTMLDivElement>(null)
  const idCategoria = useId()
  const idImpacto = useId()
  const idUrgencia = useId()
  const idAsignado = useId()
  const idGrupo = useId()
  const idNota = useId()
  const idDestino = useId()
  const idMotivo = useId()
  const idCierre = useId()

  const sincronizarFormularios = useCallback((data: EventDetail) => {
    setCategoria(data.category)
    setImpacto(data.impact ?? '')
    setUrgencia(data.urgency ?? '')
    setAsignadoA(data.assigned_to_ref ?? '')
    setGrupoAsignado(data.assigned_group_ref ?? '')
    setNotaTriage('')
  }, [])

  const cargarSecundarios = useCallback(async () => {
    const promesas: Promise<void>[] = [
      listarHistorialEvento(eventId, { limit: 20 })
        .then((pagina) => {
          if (Array.isArray(pagina?.results)) setHistorial(pagina.results)
        })
        .catch(() => {
          // El historial es complementario; si no responde, no bloquea el detalle.
        }),
    ]
    if (puedeGestionar) {
      promesas.push(
        obtenerTransicionesPermitidas(eventId)
          .then((res) => {
            if (Array.isArray(res?.allowed)) {
              setTransicionesPermitidas(res.allowed)
              setEstadoDestino(res.allowed[0] ?? '')
            }
          })
          .catch(() => {
            setTransicionesPermitidas([])
            setEstadoDestino('')
          }),
      )
    }
    await Promise.all(promesas)
  }, [eventId, puedeGestionar])

  const cargar = useCallback(() => {
    setCargando(true)
    setError('')
    setMensajeExito('')
    setErrorAccion('')
    cargarDetalleEvento(eventId).then(
      (data) => {
        setDetalle(data)
        sincronizarFormularios(data)
        setCargando(false)
        void cargarSecundarios()
      },
      (err: unknown) => {
        setError(mensajeDeError(err, 'No se pudo cargar el detalle del evento.'))
        setCargando(false)
      },
    )
  }, [eventId, sincronizarFormularios, cargarSecundarios])

  useEffect(() => {
    cargar()
  }, [cargar])

  useEffect(() => {
    const previo = document.activeElement instanceof HTMLElement ? document.activeElement : null
    const overflowPrevio = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    dialogRef.current?.focus()

    function onKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        onClose()
        return
      }
      if (e.key !== 'Tab' || !dialogRef.current) return
      const enfocables = Array.from(
        dialogRef.current.querySelectorAll<HTMLElement>(
          'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
        ),
      )
      if (enfocables.length === 0) return
      const primero = enfocables[0]
      const ultimo = enfocables[enfocables.length - 1]
      if (
        e.shiftKey &&
        (document.activeElement === primero || document.activeElement === dialogRef.current)
      ) {
        e.preventDefault()
        ultimo.focus()
      } else if (!e.shiftKey && document.activeElement === ultimo) {
        e.preventDefault()
        primero.focus()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => {
      window.removeEventListener('keydown', onKeyDown)
      document.body.style.overflow = overflowPrevio
      previo?.focus()
    }
  }, [onClose])

  async function guardarTriage(e: React.FormEvent) {
    e.preventDefault()
    if (!detalle) return
    setErrorAccion('')
    setMensajeExito('')

    const cambios: EventUpdate = {}
    if (categoria !== detalle.category) cambios.category = categoria
    if (impacto && impacto !== detalle.impact) cambios.impact = impacto
    if (urgencia && urgencia !== detalle.urgency) cambios.urgency = urgencia
    const asignadoLimpio = asignadoA.trim()
    if (asignadoLimpio !== (detalle.assigned_to_ref ?? '')) {
      cambios.assigned_to_ref = asignadoLimpio || null
    }
    const grupoLimpio = grupoAsignado.trim()
    if (grupoLimpio !== (detalle.assigned_group_ref ?? '')) {
      cambios.assigned_group_ref = grupoLimpio || null
    }
    const notaLimpia = notaTriage.trim()
    if (notaLimpia) cambios.note = notaLimpia

    if (Object.keys(cambios).length === 0) {
      setErrorAccion('Modifica al menos un campo o agrega una nota antes de guardar el triage.')
      return
    }

    setGuardandoTriage(true)
    try {
      const actualizado = await actualizarEvento(eventId, cambios)
      setDetalle((prev) => (prev ? { ...prev, ...actualizado } : actualizado))
      sincronizarFormularios(actualizado)
      setMensajeExito('Cambios de triage guardados correctamente.')
      void cargarSecundarios()
      onActualizado?.()
    } catch (err: unknown) {
      setErrorAccion(mensajeDeError(err, 'No se pudieron guardar los cambios de triage.'))
    } finally {
      setGuardandoTriage(false)
    }
  }

  async function aplicarTransicion(e: React.FormEvent) {
    e.preventDefault()
    if (!estadoDestino) return
    setErrorAccion('')
    setMensajeExito('')
    setAplicandoTransicion(true)
    try {
      const actualizado = await transicionarEvento(eventId, {
        to_state: estadoDestino,
        ...(motivoTransicion.trim() ? { reason: motivoTransicion.trim() } : {}),
        ...(estadoDestino === 'CLOSED' && codigoCierre ? { closure_code: codigoCierre } : {}),
      })
      setDetalle((prev) => (prev ? { ...prev, ...actualizado } : actualizado))
      sincronizarFormularios(actualizado)
      setMotivoTransicion('')
      setCodigoCierre('')
      setMensajeExito(`Estado actualizado a ${ESTADO_LABEL[actualizado.state]}.`)
      void cargarSecundarios()
      onActualizado?.()
    } catch (err: unknown) {
      setErrorAccion(mensajeDeError(err, 'No se pudo aplicar la transición de estado.'))
    } finally {
      setAplicandoTransicion(false)
    }
  }

  async function contestarEncuesta(resolved: boolean) {
    setErrorAccion('')
    setMensajeExito('')
    setEnviandoEncuesta(true)
    try {
      const actualizado = await responderEncuestaKb(eventId, resolved)
      setDetalle((prev) => (prev ? { ...prev, ...actualizado } : actualizado))
      setMensajeExito(
        resolved
          ? 'Gracias por confirmar. El evento se cerró como resuelto por la KB.'
          : 'Respuesta registrada. El evento continuó a clasificación normal.',
      )
      void cargarSecundarios()
      onActualizado?.()
    } catch (err: unknown) {
      setErrorAccion(mensajeDeError(err, 'No se pudo registrar tu respuesta de la encuesta.'))
    } finally {
      setEnviandoEncuesta(false)
    }
  }

  async function registrarNotaEnEvento(nota: string) {
    if (!detalle) return
    try {
      let actualizado = await actualizarEvento(eventId, { note: nota })
      if (detalle.state === 'NEW' && transicionesPermitidas.includes('ASSIGNED')) {
        actualizado = await transicionarEvento(eventId, {
          to_state: 'ASSIGNED',
          reason: nota,
        })
      }
      setDetalle((prev) => (prev ? { ...prev, ...actualizado } : actualizado))
      sincronizarFormularios(actualizado)
      void cargarSecundarios()
      onActualizado?.()
    } catch {
      // Si el evento ya está en un estado que no admite nota/transición, el registro derivado ya quedó creado.
    }
  }

  async function derivarEvento(destino: 'incident' | 'problem' | 'request') {
    if (!detalle || derivandoA) return
    setErrorAccion('')
    setMensajeExito('')
    setDerivandoA(destino)
    try {
      const reportante = detalle.reporter_ref || usuarioId || 'eventos'
      if (destino === 'incident') {
        const creado = await crearIncidente({
          title: detalle.title.slice(0, 200),
          description: `${detalle.message || detalle.title}\n\nOrigen: Evento ${detalle.id}`,
          impact: mapearImpactoIncidente(detalle.impact),
          urgency: mapearUrgenciaIncidente(detalle.urgency),
          reported_by: reportante,
          assignment_group: 'nivel-1',
          source_event_id: detalle.id,
          ...(detalle.service_code ? { affected_service: detalle.service_code } : {}),
        })
        await registrarNotaEnEvento(`Escalado a Incidencias (${creado.code}).`)
        setDestinoDerivado({ tipo: 'incident', codigo: creado.code })
        setMensajeExito(`Evento escalado como incidencia ${creado.code}.`)
      } else if (destino === 'problem') {
        const creado = await crearProblema({
          titulo: detalle.title.slice(0, 200),
          descripcion: `${detalle.message || detalle.title}\n\nDerivado desde evento ${detalle.id} (${detalle.occurrence_count} ocurrencias).`,
          prioridad: mapearPrioridadProblema(detalle.priority, detalle.event_type),
          origen: detalle.occurrence_count > 1 ? 'patron' : 'manual',
        })
        const etiqueta = `PRB-${String(creado.id).padStart(3, '0')}`
        await registrarNotaEnEvento(`Derivado a Problemas (${etiqueta}).`)
        setDestinoDerivado({ tipo: 'problem', id: creado.id, etiqueta })
        setMensajeExito(`Evento derivado a Problemas como ${etiqueta}.`)
      } else {
        const servicios = await listarServiciosPeticiones().catch(() => [])
        const servicioId = Array.isArray(servicios) && servicios.length > 0 ? servicios[0].id : 1
        const creada = await crearPeticion({
          tipo: 'servicio',
          servicio: servicioId,
          titulo: detalle.title.slice(0, 150),
          descripcion: detalle.message || detalle.title,
          solicitante_id: reportante,
          evento_id: detalle.id,
        })
        const folio = `REQ-${creada.id.slice(0, 8).toUpperCase()}`
        await registrarNotaEnEvento(`Convertido en petición (${folio}).`)
        setDestinoDerivado({ tipo: 'request', folio })
        setMensajeExito(`Evento registrado en Peticiones (${folio}).`)
      }
    } catch (err: unknown) {
      setErrorAccion(mensajeDeError(err, 'No se pudo derivar el evento al módulo seleccionado.'))
    } finally {
      setDerivandoA(null)
    }
  }

  const tienePayload = detalle && Object.keys(detalle.payload ?? {}).length > 0
  const puedeResponderEncuesta =
    Boolean(detalle?.kb_response) &&
    detalle?.kb_response?.status === 'AWAITING_FEEDBACK' &&
    Boolean(usuarioId) &&
    detalle?.reporter_ref === usuarioId

  return createPortal(
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-labelledby="event-detail-title"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <div
        ref={dialogRef}
        tabIndex={-1}
        className="bg-white border border-border rounded-xl shadow-xl w-full max-w-3xl max-h-[90vh] flex flex-col overflow-hidden focus:outline-none"
      >
        <div className="px-4 sm:px-6 py-4 border-b border-border flex items-start justify-between gap-4">
          <div className="min-w-0">
            <p className="font-mono text-xs text-slate-600 truncate">{eventId}</p>
            <h4
              id="event-detail-title"
              className="text-base sm:text-lg font-bold text-slate-900 mt-0.5 break-words"
            >
              {detalle ? detalle.title : 'Detalle del evento'}
            </h4>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            aria-label="Cerrar detalle"
            onClick={onClose}
          >
            <X size={18} aria-hidden="true" />
          </Button>
        </div>

        <div className="p-4 sm:p-6 overflow-y-auto space-y-5 text-sm">
          {cargando && (
            <p role="status" aria-live="polite" className="text-slate-600 text-center py-6">
              Cargando detalle…
            </p>
          )}

          {!cargando && error && (
            <div
              role="alert"
              className="rounded-lg border border-red-200 bg-red-50 p-4 text-red-700"
            >
              <p className="font-semibold">No se pudo obtener el detalle del evento.</p>
              <p className="text-xs mt-1">{error}</p>
              <Button size="sm" variant="outline" className="mt-3" onClick={cargar}>
                Reintentar
              </Button>
            </div>
          )}

          {!cargando && !error && detalle && (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant={TIPO_BADGE[detalle.event_type]}>
                  {TIPO_LABEL[detalle.event_type]}
                </Badge>
                <Badge variant="outline">{ESTADO_LABEL[detalle.state]}</Badge>
                <Badge variant="default">{CATEGORIA_LABEL[detalle.category]}</Badge>
                {detalle.priority && <Badge variant="warning">Prioridad {detalle.priority}</Badge>}
              </div>

              {mensajeExito && (
                <div
                  role="status"
                  aria-live="polite"
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-800"
                >
                  <span>{mensajeExito}</span>
                  {destinoDerivado?.tipo === 'incident' && onOpenIncident && (
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() => {
                        onClose()
                        onOpenIncident(destinoDerivado.codigo)
                      }}
                    >
                      Abrir {destinoDerivado.codigo}
                      <ArrowUpRight size={14} aria-hidden="true" />
                    </Button>
                  )}
                  {destinoDerivado?.tipo === 'problem' && onOpenProblem && (
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() => {
                        onClose()
                        onOpenProblem(destinoDerivado.id)
                      }}
                    >
                      Abrir {destinoDerivado.etiqueta}
                      <ArrowUpRight size={14} aria-hidden="true" />
                    </Button>
                  )}
                  {destinoDerivado?.tipo === 'request' && onOpenRequests && (
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() => {
                        onClose()
                        onOpenRequests()
                      }}
                    >
                      Ver en Peticiones
                      <ArrowUpRight size={14} aria-hidden="true" />
                    </Button>
                  )}
                </div>
              )}

              {errorAccion && (
                <div
                  role="alert"
                  className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-700"
                >
                  {errorAccion}
                </div>
              )}

              <div className="rounded-lg bg-slate-50 border border-border p-4">
                <p className="text-xs font-semibold uppercase text-slate-600 mb-1">Mensaje</p>
                <p className="text-slate-800 whitespace-pre-wrap">{detalle.message}</p>
              </div>

              {detalle.kb_response && (
                <div className="rounded-lg border border-emerald-200 bg-emerald-50/50 p-4 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <BookOpen size={16} className="text-emerald-700" aria-hidden="true" />
                      <p className="text-xs font-semibold uppercase text-emerald-800">
                        Auto-respuesta de Base de Conocimiento (R2)
                      </p>
                    </div>
                    <Badge variant="success">
                      {KB_RESPUESTA_LABEL[detalle.kb_response.status]}
                    </Badge>
                  </div>
                  <div className="rounded-lg bg-white border border-emerald-200 p-3 space-y-1.5">
                    <p className="text-sm font-semibold text-slate-900">
                      {detalle.kb_response.solution.title}
                    </p>
                    <p className="text-xs text-slate-700 whitespace-pre-wrap">
                      {detalle.kb_response.solution.content}
                    </p>
                  </div>
                  <div className="text-xs text-slate-600 space-y-2">
                    <p>
                      <span className="font-semibold text-slate-800">Encuesta:</span>{' '}
                      {detalle.kb_response.survey.question} · Vence:{' '}
                      {fechaHora(detalle.kb_response.survey.expires_at)}
                    </p>
                    {puedeResponderEncuesta && (
                      <div className="flex flex-wrap gap-2">
                        <Button
                          type="button"
                          size="sm"
                          variant="primary"
                          disabled={enviandoEncuesta}
                          onClick={() => void contestarEncuesta(true)}
                        >
                          <CheckCircle2 size={14} aria-hidden="true" />
                          Me sirvió
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          disabled={enviandoEncuesta}
                          onClick={() => void contestarEncuesta(false)}
                        >
                          <XCircle size={14} aria-hidden="true" />
                          No me sirvió
                        </Button>
                      </div>
                    )}
                  </div>
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                <div className="rounded-lg border border-border p-3 space-y-1">
                  <p className="font-semibold text-slate-600 uppercase">Origen y Servicio</p>
                  <p>
                    <span className="text-slate-600">Origen:</span>{' '}
                    {detalle.origin === 'SYSTEM' ? 'Sistema' : 'Usuario'}
                  </p>
                  <p>
                    <span className="text-slate-600">Fuente:</span> {detalle.source_name ?? '—'}
                  </p>
                  <p>
                    <span className="text-slate-600">Servicio:</span>{' '}
                    {detalle.service
                      ? `${detalle.service.name} (${detalle.service.code} · ${IMPORTANCIA_SERVICIO_LABEL[detalle.service.importance]})`
                      : (detalle.service_code ?? '—')}
                  </p>
                  <p>
                    <span className="text-slate-600">Ocurrencias:</span> {detalle.occurrence_count}
                  </p>
                </div>

                <div className="rounded-lg border border-border p-3 space-y-1">
                  <p className="font-semibold text-slate-600 uppercase">
                    Clasificación y Asignación
                  </p>
                  <p>
                    <span className="text-slate-600">Impacto / Urgencia:</span>{' '}
                    {detalle.impact ? IMPACTO_URGENCIA_LABEL[detalle.impact] : '—'} /{' '}
                    {detalle.urgency ? IMPACTO_URGENCIA_LABEL[detalle.urgency] : '—'}
                  </p>
                  <p>
                    <span className="text-slate-600">Asignado a:</span>{' '}
                    {detalle.assigned_to_ref ?? 'Sin asignar'}
                  </p>
                  <p>
                    <span className="text-slate-600">Grupo:</span>{' '}
                    {detalle.assigned_group_ref ?? '—'}
                  </p>
                  <p>
                    <span className="text-slate-600">Requiere acción:</span>{' '}
                    {detalle.action_required ? 'Sí' : 'No'}
                  </p>
                </div>

                <div className="rounded-lg border border-border p-3 space-y-1">
                  <p className="font-semibold text-slate-600 uppercase">Tiempos y SLA</p>
                  <p>
                    <span className="text-slate-600">Primera detección:</span>{' '}
                    {fechaHora(detalle.first_seen_at)}
                  </p>
                  <p>
                    <span className="text-slate-600">Última detección:</span>{' '}
                    {fechaHora(detalle.last_seen_at)}
                  </p>
                  <p>
                    <span className="text-slate-600">Vencimiento respuesta:</span>{' '}
                    {fechaHora(detalle.response_due_at)}
                  </p>
                  <p>
                    <span className="text-slate-600">Vencimiento resolución:</span>{' '}
                    {fechaHora(detalle.resolution_due_at)}
                  </p>
                </div>

                <div className="rounded-lg border border-border p-3 space-y-1">
                  <p className="font-semibold text-slate-600 uppercase">Cierre y Huella</p>
                  <p>
                    <span className="text-slate-600">Resuelto:</span>{' '}
                    {fechaHora(detalle.resolved_at)}
                  </p>
                  <p>
                    <span className="text-slate-600">Cerrado:</span> {fechaHora(detalle.closed_at)}
                  </p>
                  <p>
                    <span className="text-slate-600">Código de cierre:</span>{' '}
                    {detalle.closure_code ? CIERRE_LABEL[detalle.closure_code] : '—'}
                  </p>
                  <p className="truncate" title={detalle.fingerprint}>
                    <span className="text-slate-600">Fingerprint:</span>{' '}
                    <span className="font-mono">{detalle.fingerprint.slice(0, 16)}…</span>
                  </p>
                </div>
              </div>

              {puedeGestionar && (
                <div className="rounded-lg border border-border bg-slate-50/70 p-4 space-y-4">
                  <div className="space-y-2 pb-3 border-b border-border">
                    <p className="text-xs font-semibold uppercase text-slate-700">
                      Escalar o Derivar Evento a otro Módulo ITIL
                    </p>
                    <p className="text-xs text-slate-600">
                      Crea el registro correspondiente vinculado a este evento y actualiza su
                      seguimiento:
                    </p>
                    <div className="flex flex-wrap gap-2">
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={derivandoA !== null || detalle.state === 'CLOSED'}
                        onClick={() => void derivarEvento('incident')}
                      >
                        <Flame size={14} className="text-red-600" aria-hidden="true" />
                        {derivandoA === 'incident' ? 'Escalando…' : 'Escalar a Incidencia'}
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={derivandoA !== null || detalle.state === 'CLOSED'}
                        onClick={() => void derivarEvento('problem')}
                      >
                        <ShieldAlert size={14} className="text-amber-600" aria-hidden="true" />
                        {derivandoA === 'problem' ? 'Derivando…' : 'Derivar a Problema'}
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={derivandoA !== null || detalle.state === 'CLOSED'}
                        onClick={() => void derivarEvento('request')}
                      >
                        <Inbox size={14} className="text-purple-600" aria-hidden="true" />
                        {derivandoA === 'request' ? 'Creando…' : 'Convertir en Petición'}
                      </Button>
                    </div>
                  </div>

                  <div className="flex items-center gap-2">
                    <SlidersHorizontal size={16} className="text-indigo-700" aria-hidden="true" />
                    <p className="text-xs font-semibold uppercase text-slate-700">
                      Gestión y Triage del Evento
                    </p>
                  </div>

                  <form onSubmit={(e) => void guardarTriage(e)} className="space-y-3">
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                      <Field htmlFor={idCategoria} label="Categoría">
                        <Select
                          id={idCategoria}
                          value={categoria}
                          onChange={(e) => setCategoria(e.target.value as EventCategory)}
                        >
                          {CATEGORIAS.map((cat) => (
                            <option key={cat} value={cat}>
                              {CATEGORIA_LABEL[cat]}
                            </option>
                          ))}
                        </Select>
                      </Field>

                      <Field htmlFor={idImpacto} label="Impacto">
                        <Select
                          id={idImpacto}
                          value={impacto}
                          onChange={(e) => setImpacto(e.target.value as Impact | '')}
                        >
                          <option value="">Sin definir</option>
                          {IMPACTOS.map((imp) => (
                            <option key={imp} value={imp}>
                              {IMPACTO_URGENCIA_LABEL[imp]}
                            </option>
                          ))}
                        </Select>
                      </Field>

                      <Field htmlFor={idUrgencia} label="Urgencia">
                        <Select
                          id={idUrgencia}
                          value={urgencia}
                          onChange={(e) => setUrgencia(e.target.value as Urgency | '')}
                        >
                          <option value="">Sin definir</option>
                          {IMPACTOS.map((urg) => (
                            <option key={urg} value={urg}>
                              {IMPACTO_URGENCIA_LABEL[urg]}
                            </option>
                          ))}
                        </Select>
                      </Field>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      <Field htmlFor={idAsignado} label="Responsable (ID / sub)">
                        <Input
                          id={idAsignado}
                          maxLength={64}
                          value={asignadoA}
                          onChange={(e) => setAsignadoA(e.target.value)}
                          placeholder="Ej. agente-n1-01"
                        />
                      </Field>

                      <Field htmlFor={idGrupo} label="Grupo asignado">
                        <Input
                          id={idGrupo}
                          maxLength={64}
                          value={grupoAsignado}
                          onChange={(e) => setGrupoAsignado(e.target.value)}
                          placeholder="Ej. mesa-n1"
                        />
                      </Field>
                    </div>

                    <Field htmlFor={idNota} label="Nota interna de triage">
                      <Input
                        id={idNota}
                        value={notaTriage}
                        onChange={(e) => setNotaTriage(e.target.value)}
                        placeholder="Motivo de reclasificación o asignación…"
                      />
                    </Field>

                    <div className="flex justify-end">
                      <Button type="submit" size="sm" variant="primary" disabled={guardandoTriage}>
                        {guardandoTriage ? 'Guardando triage…' : 'Guardar triage'}
                      </Button>
                    </div>
                  </form>

                  {transicionesPermitidas.length > 0 && (
                    <form
                      onSubmit={(e) => void aplicarTransicion(e)}
                      className="pt-3 border-t border-border space-y-3"
                    >
                      <p className="text-xs font-semibold uppercase text-slate-700">
                        Cambiar Estado del Evento
                      </p>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                        <Field htmlFor={idDestino} label="Nuevo estado">
                          <Select
                            id={idDestino}
                            value={estadoDestino}
                            onChange={(e) => setEstadoDestino(e.target.value as EventState)}
                          >
                            {transicionesPermitidas.map((est) => (
                              <option key={est} value={est}>
                                {ESTADO_LABEL[est]}
                              </option>
                            ))}
                          </Select>
                        </Field>

                        {estadoDestino === 'CLOSED' && (
                          <Field htmlFor={idCierre} label="Código de cierre">
                            <Select
                              id={idCierre}
                              value={codigoCierre}
                              onChange={(e) => setCodigoCierre(e.target.value as ClosureCode | '')}
                            >
                              <option value="">Por defecto</option>
                              {CODIGOS_CIERRE.map((cod) => (
                                <option key={cod} value={cod}>
                                  {CIERRE_LABEL[cod]}
                                </option>
                              ))}
                            </Select>
                          </Field>
                        )}
                      </div>

                      <Field htmlFor={idMotivo} label="Motivo de transición">
                        <Input
                          id={idMotivo}
                          value={motivoTransicion}
                          onChange={(e) => setMotivoTransicion(e.target.value)}
                          placeholder="Describe brevemente el cambio de estado…"
                        />
                      </Field>

                      <div className="flex justify-end">
                        <Button
                          type="submit"
                          size="sm"
                          variant="secondary"
                          disabled={aplicandoTransicion || !estadoDestino}
                        >
                          {aplicandoTransicion ? 'Aplicando transición…' : 'Aplicar transición'}
                        </Button>
                      </div>
                    </form>
                  )}
                </div>
              )}

              {historial.length > 0 && (
                <div>
                  <div className="flex items-center gap-1.5 mb-2">
                    <History size={14} className="text-slate-600" aria-hidden="true" />
                    <p className="text-xs font-semibold uppercase text-slate-600">
                      Historial de Cambios ({historial.length})
                    </p>
                  </div>
                  <ol
                    aria-label="Historial de cambios del evento"
                    className="border border-border rounded-lg divide-y divide-slate-100 text-xs"
                  >
                    {historial.map((entrada) => (
                      <li key={entrada.id} className="px-3 py-2.5 space-y-1">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge variant="outline">
                              {CAMBIO_HISTORIAL_LABEL[entrada.change_type] ?? entrada.change_type}
                            </Badge>
                            {entrada.from_state && entrada.to_state && (
                              <span className="font-medium text-slate-800">
                                {ESTADO_LABEL[entrada.from_state]} →{' '}
                                {ESTADO_LABEL[entrada.to_state]}
                              </span>
                            )}
                            {entrada.rule_code && (
                              <span className="font-mono text-indigo-700">{entrada.rule_code}</span>
                            )}
                          </div>
                          <span className="text-slate-600">{fechaHora(entrada.changed_at)}</span>
                        </div>
                        {entrada.description && (
                          <p className="text-slate-700">{entrada.description}</p>
                        )}
                        <p className="text-slate-600">
                          Actor: {ACTOR_LABEL[entrada.actor_type] ?? entrada.actor_type}
                          {entrada.actor_ref ? ` (${entrada.actor_ref})` : ''}
                        </p>
                      </li>
                    ))}
                  </ol>
                </div>
              )}

              <div>
                <p className="text-xs font-semibold uppercase text-slate-600 mb-2">
                  Historial de Enrutamiento ({detalle.routing.length})
                </p>
                {detalle.routing.length === 0 ? (
                  <p className="text-xs text-slate-600">Sin registros de enrutamiento.</p>
                ) : (
                  <div className="border border-border rounded-lg overflow-x-auto">
                    <table
                      aria-label="Historial de enrutamiento"
                      className="w-full min-w-[460px] text-left text-xs"
                    >
                      <thead className="bg-slate-50 text-slate-600 uppercase border-b border-border">
                        <tr>
                          <th scope="col" className="px-3 py-2">
                            Destino
                          </th>
                          <th scope="col" className="px-3 py-2">
                            Regla
                          </th>
                          <th scope="col" className="px-3 py-2">
                            Estado
                          </th>
                          <th scope="col" className="px-3 py-2">
                            Ref. remota
                          </th>
                          <th scope="col" className="px-3 py-2">
                            Intentos
                          </th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {detalle.routing.map((r, idx) => (
                          <tr key={`${r.rule_code}-${idx}`}>
                            <td className="px-3 py-2">{DESTINO_LABEL[r.destination]}</td>
                            <td className="px-3 py-2 font-mono">{r.rule_code}</td>
                            <td className="px-3 py-2">{r.status}</td>
                            <td className="px-3 py-2 font-mono">{r.remote_id ?? '—'}</td>
                            <td className="px-3 py-2">{r.attempts}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              {tienePayload && (
                <div>
                  <p className="text-xs font-semibold uppercase text-slate-600 mb-1">Payload</p>
                  <pre className="rounded-lg bg-slate-900 text-slate-100 p-3 text-xs overflow-x-auto">
                    {JSON.stringify(detalle.payload, null, 2)}
                  </pre>
                </div>
              )}
            </>
          )}
        </div>

        <div className="px-4 sm:px-6 py-3 border-t border-border flex justify-end">
          <Button type="button" variant="outline" size="sm" onClick={onClose}>
            Cerrar
          </Button>
        </div>
      </div>
    </div>,
    document.body,
  )
}
