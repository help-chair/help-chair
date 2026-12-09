import { useCallback, useEffect, useState } from 'react'
import {
  Activity,
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  Clock,
  Eye,
  Filter,
  Info,
  Search,
  ShieldAlert,
  X,
} from 'lucide-react'
import { mensajeDeError } from '@/api/client'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { EventDetailModal } from './EventDetailModal'
import { cargarPaginaEventos } from './api'
import { CATEGORIA_LABEL, DESTINO_LABEL, ESTADO_LABEL, TIPO_BADGE, TIPO_LABEL, hora } from './data'
import type { EventCategory, EventListItem, EventState, EventType } from './types'
import { useEsEscritorio } from './useEsEscritorio'

const PAGE_SIZE = 20

type FiltroTipo = EventType | 'all'
type FiltroEstado = EventState | 'all'
type FiltroCategoria = EventCategory | 'all'
type EstadoCarga = 'cargando' | 'lista' | 'error'

const ESTADOS = Object.keys(ESTADO_LABEL) as EventState[]
const CATEGORIAS = Object.keys(CATEGORIA_LABEL) as EventCategory[]

interface EventsPageProps {
  /** Habilita acciones de triage y transiciones en el modal de detalle. */
  puedeGestionar?: boolean
  /** `sub` del usuario autenticado (para encuesta KB si reportó el evento). */
  usuarioId?: string
  /** Navegación directa tras escalar o derivar un evento hacia otro módulo. */
  onOpenIncident?: (incidentCode: string) => void
  onOpenProblem?: (problemId: number) => void
  onOpenRequests?: () => void
}

export function EventsPage({
  puedeGestionar = false,
  usuarioId,
  onOpenIncident,
  onOpenProblem,
  onOpenRequests,
}: EventsPageProps = {}) {
  const [eventos, setEventos] = useState<EventListItem[]>([])
  const [total, setTotal] = useState(0)
  const [carga, setCarga] = useState<EstadoCarga>('cargando')
  const [errorCarga, setErrorCarga] = useState('')

  const [filtroTipo, setFiltroTipo] = useState<FiltroTipo>('all')
  const [filtroEstado, setFiltroEstado] = useState<FiltroEstado>('all')
  const [filtroCategoria, setFiltroCategoria] = useState<FiltroCategoria>('all')
  const [busqueda, setBusqueda] = useState('')
  const [busquedaAplicada, setBusquedaAplicada] = useState('')
  const [offset, setOffset] = useState(0)
  const [eventoSeleccionado, setEventoSeleccionado] = useState<string | null>(null)
  const esEscritorio = useEsEscritorio()

  useEffect(() => {
    const limpio = busqueda.trim()
    if (limpio === busquedaAplicada) return
    const timer = window.setTimeout(() => {
      setOffset(0)
      setBusquedaAplicada(limpio)
    }, 250)
    return () => window.clearTimeout(timer)
  }, [busqueda, busquedaAplicada])

  const cargar = useCallback(() => {
    setCarga('cargando')
    cargarPaginaEventos({
      ordering: '-last_seen_at',
      limit: PAGE_SIZE,
      offset,
      ...(filtroTipo !== 'all' ? { event_type: filtroTipo } : {}),
      ...(filtroEstado !== 'all' ? { state: filtroEstado } : {}),
      ...(filtroCategoria !== 'all' ? { category: filtroCategoria } : {}),
      ...(busquedaAplicada ? { search: busquedaAplicada } : {}),
    }).then(
      (pagina) => {
        setEventos(pagina.results)
        setTotal(pagina.count)
        setCarga('lista')
      },
      (error: unknown) => {
        setErrorCarga(mensajeDeError(error, 'Verifica tu conexión con el servicio de Eventos.'))
        setCarga('error')
      },
    )
  }, [offset, filtroTipo, filtroEstado, filtroCategoria, busquedaAplicada])

  useEffect(() => {
    cargar()
  }, [cargar])

  function seleccionarTipo(nuevo: FiltroTipo) {
    setOffset(0)
    setFiltroTipo(nuevo)
  }

  function seleccionarEstado(nuevo: FiltroEstado) {
    setOffset(0)
    setFiltroEstado(nuevo)
  }

  function seleccionarCategoria(nuevo: FiltroCategoria) {
    setOffset(0)
    setFiltroCategoria(nuevo)
  }

  const conteoEnPagina = (tipo: EventType) => eventos.filter((e) => e.event_type === tipo).length
  const totalPaginas = Math.max(1, Math.ceil(total / PAGE_SIZE))
  const paginaActual = Math.floor(offset / PAGE_SIZE) + 1
  const inicio = total === 0 ? 0 : offset + 1
  const fin = Math.min(offset + eventos.length, total)

  return (
    <div className="space-y-6">
      {/* Banner de Práctica ITIL */}
      <div className="bg-white border border-border p-6 rounded-xl shadow-sm flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <span className="p-2 bg-indigo-50 text-indigo-700 rounded-lg" aria-hidden="true">
              <Activity size={20} />
            </span>
            <h3 className="text-xl font-bold text-slate-900">
              Gestión de Eventos y Monitoreo (Monitoring &amp; Event Management)
            </h3>
          </div>
          <p className="text-sm text-slate-600 mt-1 max-w-3xl">
            Punto de entrada y correlación del stack. Clasifica y enruta señales operacionales según
            las 9 reglas ITIL v4 hacia Incidencias, Peticiones o Problemas.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Badge variant="outline" className="text-xs">
            Motor de Reglas v1
          </Badge>
        </div>
      </div>

      {/* Contadores / Filtros por Severidad */}
      <div
        className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4"
        role="group"
        aria-label="Filtrar por severidad"
      >
        <button
          type="button"
          aria-pressed={filtroTipo === 'all'}
          onClick={() => seleccionarTipo('all')}
          className={`p-4 rounded-xl border text-left transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 ${
            filtroTipo === 'all'
              ? 'bg-slate-900 text-white border-slate-900 shadow-md'
              : 'bg-white text-slate-800 border-border hover:bg-slate-50'
          }`}
        >
          <p
            className={`text-xs font-semibold uppercase ${
              filtroTipo === 'all' ? 'text-slate-100' : 'text-slate-600'
            }`}
          >
            Todos los Eventos
          </p>
          <p className="text-2xl font-bold mt-1">{filtroTipo === 'all' ? total : eventos.length}</p>
        </button>

        <button
          type="button"
          aria-pressed={filtroTipo === 'INFORMATION'}
          onClick={() => seleccionarTipo('INFORMATION')}
          className={`p-4 rounded-xl border text-left transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 ${
            filtroTipo === 'INFORMATION'
              ? 'bg-blue-700 text-white border-blue-700 shadow-md'
              : 'bg-white text-slate-800 border-border hover:bg-blue-50/50'
          }`}
        >
          <div className="flex items-center justify-between">
            <p
              className={`text-xs font-semibold uppercase ${
                filtroTipo === 'INFORMATION' ? 'text-slate-100' : 'text-slate-600'
              }`}
            >
              Informativos
            </p>
            <Info size={16} aria-hidden="true" />
          </div>
          <p className="text-2xl font-bold mt-1">{conteoEnPagina('INFORMATION')}</p>
        </button>

        <button
          type="button"
          aria-pressed={filtroTipo === 'WARNING'}
          onClick={() => seleccionarTipo('WARNING')}
          className={`p-4 rounded-xl border text-left transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 ${
            filtroTipo === 'WARNING'
              ? 'bg-amber-800 text-white border-amber-800 shadow-md'
              : 'bg-white text-slate-800 border-border hover:bg-amber-50/50'
          }`}
        >
          <div className="flex items-center justify-between">
            <p
              className={`text-xs font-semibold uppercase ${
                filtroTipo === 'WARNING' ? 'text-slate-100' : 'text-slate-600'
              }`}
            >
              Advertencias
            </p>
            <AlertTriangle size={16} aria-hidden="true" />
          </div>
          <p className="text-2xl font-bold mt-1">{conteoEnPagina('WARNING')}</p>
        </button>

        <button
          type="button"
          aria-pressed={filtroTipo === 'EXCEPTION'}
          onClick={() => seleccionarTipo('EXCEPTION')}
          className={`p-4 rounded-xl border text-left transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 ${
            filtroTipo === 'EXCEPTION'
              ? 'bg-red-700 text-white border-red-700 shadow-md'
              : 'bg-white text-slate-800 border-border hover:bg-red-50/50'
          }`}
        >
          <div className="flex items-center justify-between">
            <p
              className={`text-xs font-semibold uppercase ${
                filtroTipo === 'EXCEPTION' ? 'text-slate-100' : 'text-slate-600'
              }`}
            >
              Excepciones
            </p>
            <ShieldAlert size={16} aria-hidden="true" />
          </div>
          <p className="text-2xl font-bold mt-1">{conteoEnPagina('EXCEPTION')}</p>
        </button>
      </div>

      {carga === 'error' && (
        <div
          role="alert"
          className="rounded-xl border border-red-200 bg-red-50 p-6 text-sm text-red-700"
        >
          <p className="font-semibold">No se pudieron cargar los eventos.</p>
          <p className="mt-1 text-xs text-red-700">{errorCarga}</p>
          <Button size="sm" variant="outline" className="mt-3" onClick={cargar}>
            Reintentar
          </Button>
        </div>
      )}

      {carga !== 'error' && (
        <Card className="overflow-hidden">
          <div className="p-4 border-b border-border flex flex-col lg:flex-row lg:items-center justify-between gap-3">
            <div className="flex flex-col sm:flex-row flex-1 gap-3">
              <div className="relative flex-1 max-w-md">
                <Search
                  size={16}
                  aria-hidden="true"
                  className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-600"
                />
                <input
                  type="text"
                  aria-label="Buscar eventos"
                  maxLength={100}
                  value={busqueda}
                  onChange={(e) => setBusqueda(e.target.value)}
                  placeholder="Buscar por título o mensaje…"
                  className="w-full pl-9 pr-4 py-2 text-sm border border-border rounded-lg bg-surface focus:outline-none focus:ring-2 focus:ring-primary"
                />
              </div>

              <select
                aria-label="Filtrar por estado"
                value={filtroEstado}
                onChange={(e) => seleccionarEstado(e.target.value as FiltroEstado)}
                className="px-3 py-2 text-sm border border-border rounded-lg bg-white text-slate-700 focus:outline-none focus:ring-2 focus:ring-primary"
              >
                <option value="all">Todos los estados</option>
                {ESTADOS.map((estado) => (
                  <option key={estado} value={estado}>
                    {ESTADO_LABEL[estado]}
                  </option>
                ))}
              </select>

              <select
                aria-label="Filtrar por categoría"
                value={filtroCategoria}
                onChange={(e) => seleccionarCategoria(e.target.value as FiltroCategoria)}
                className="px-3 py-2 text-sm border border-border rounded-lg bg-white text-slate-700 focus:outline-none focus:ring-2 focus:ring-primary"
              >
                <option value="all">Todas las categorías</option>
                {CATEGORIAS.map((cat) => (
                  <option key={cat} value={cat}>
                    {CATEGORIA_LABEL[cat]}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex items-center gap-2 text-xs text-slate-600" aria-live="polite">
              <Filter size={14} aria-hidden="true" />
              <span>
                Mostrando {inicio}–{fin} de {total} eventos
              </span>
            </div>
          </div>

          {carga === 'cargando' ? (
            <div
              role="status"
              aria-live="polite"
              className="p-8 text-center text-sm text-slate-600"
            >
              Cargando eventos…
            </div>
          ) : (
            <>
              {esEscritorio ? (
                <div className="overflow-x-auto">
                  <table
                    aria-label="Lista de eventos operacionales"
                    className="w-full min-w-[760px] text-left text-sm"
                  >
                    <thead className="bg-slate-50 text-slate-600 text-xs uppercase border-b border-border">
                      <tr>
                        <th scope="col" className="px-6 py-3 font-semibold">
                          ID / Hora
                        </th>
                        <th scope="col" className="px-6 py-3 font-semibold">
                          Tipo ITIL
                        </th>
                        <th scope="col" className="px-6 py-3 font-semibold">
                          Descripción del Evento
                        </th>
                        <th scope="col" className="px-6 py-3 font-semibold">
                          Origen / Servicio
                        </th>
                        <th scope="col" className="px-6 py-3 font-semibold">
                          Destino
                        </th>
                        <th scope="col" className="px-6 py-3 font-semibold">
                          Estado
                        </th>
                        <th scope="col" className="px-6 py-3 font-semibold text-right">
                          Detalle
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {eventos.map((evt) => (
                        <tr key={evt.id} className="hover:bg-slate-50/80 transition-colors">
                          <td className="px-6 py-4 whitespace-nowrap">
                            <span className="font-mono text-xs font-semibold text-slate-700 block">
                              {evt.id.slice(0, 8)}
                            </span>
                            <span className="text-xs text-slate-600 flex items-center gap-1 mt-0.5">
                              <Clock size={12} aria-hidden="true" /> {hora(evt.last_seen_at)}
                              {evt.occurrence_count > 1 && <span>· ×{evt.occurrence_count}</span>}
                            </span>
                          </td>
                          <td className="px-6 py-4 whitespace-nowrap">
                            <Badge variant={TIPO_BADGE[evt.event_type]}>
                              {evt.event_type === 'EXCEPTION' && (
                                <AlertTriangle size={12} aria-hidden="true" />
                              )}
                              {TIPO_LABEL[evt.event_type]}
                            </Badge>
                          </td>
                          <td className="px-6 py-4">
                            <p className="font-medium text-slate-800">{evt.title}</p>
                            <p className="text-xs text-slate-600 mt-0.5">
                              {CATEGORIA_LABEL[evt.category]}
                              {evt.priority ? ` · ${evt.priority}` : ''}
                            </p>
                          </td>
                          <td className="px-6 py-4 whitespace-nowrap text-xs text-slate-600">
                            {evt.origin === 'SYSTEM' ? 'Sistema' : 'Usuario'}
                            {evt.service_code ? ` · ${evt.service_code}` : ''}
                          </td>
                          <td className="px-6 py-4 whitespace-nowrap">
                            {evt.destination ? (
                              <Badge variant="request">{DESTINO_LABEL[evt.destination]}</Badge>
                            ) : (
                              <span className="text-xs text-slate-600" aria-label="Sin destino">
                                —
                              </span>
                            )}
                          </td>
                          <td className="px-6 py-4 whitespace-nowrap">
                            <Badge variant="outline">{ESTADO_LABEL[evt.state]}</Badge>
                          </td>
                          <td className="px-6 py-4 whitespace-nowrap text-right">
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              aria-label={`Ver detalle de ${evt.title}`}
                              onClick={() => setEventoSeleccionado(evt.id)}
                            >
                              <Eye size={14} aria-hidden="true" />
                              Ver
                            </Button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <ul
                  aria-label="Lista de eventos operacionales"
                  className="divide-y divide-slate-100"
                >
                  {eventos.map((evt) => (
                    <li key={evt.id} className="p-4 space-y-2.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge variant={TIPO_BADGE[evt.event_type]}>
                            {evt.event_type === 'EXCEPTION' && (
                              <AlertTriangle size={12} aria-hidden="true" />
                            )}
                            {TIPO_LABEL[evt.event_type]}
                          </Badge>
                          <Badge variant="outline">{ESTADO_LABEL[evt.state]}</Badge>
                          {evt.destination && (
                            <Badge variant="request">{DESTINO_LABEL[evt.destination]}</Badge>
                          )}
                        </div>
                        <span className="font-mono text-xs text-slate-600">
                          {evt.id.slice(0, 8)}
                        </span>
                      </div>
                      <div>
                        <p className="font-medium text-slate-900">{evt.title}</p>
                        <p className="text-xs text-slate-600 mt-0.5">
                          {CATEGORIA_LABEL[evt.category]}
                          {evt.priority ? ` · ${evt.priority}` : ''} ·{' '}
                          {evt.origin === 'SYSTEM' ? 'Sistema' : 'Usuario'}
                          {evt.service_code ? ` · ${evt.service_code}` : ''}
                        </p>
                      </div>
                      <div className="flex items-center justify-between gap-2 pt-1">
                        <span className="text-xs text-slate-600 flex items-center gap-1">
                          <Clock size={12} aria-hidden="true" /> {hora(evt.last_seen_at)}
                          {evt.occurrence_count > 1 && <span>· ×{evt.occurrence_count}</span>}
                        </span>
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          aria-label={`Ver detalle de ${evt.title}`}
                          onClick={() => setEventoSeleccionado(evt.id)}
                        >
                          <Eye size={14} aria-hidden="true" />
                          Ver
                        </Button>
                      </div>
                    </li>
                  ))}
                </ul>
              )}

              {eventos.length === 0 && (
                <div className="flex flex-col items-center gap-2 p-10 text-center">
                  <X size={24} className="text-slate-600" aria-hidden="true" />
                  <p className="text-sm font-semibold text-slate-800">No se encontraron eventos</p>
                  <p className="text-sm text-slate-600">Ajusta los filtros o la búsqueda.</p>
                </div>
              )}

              {total > 0 && (
                <div className="px-4 sm:px-6 py-3 border-t border-border flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs text-slate-600">
                  <span>
                    Página {paginaActual} de {totalPaginas}
                  </span>
                  <div className="flex items-center gap-2">
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={offset === 0}
                      onClick={() => setOffset((prev) => Math.max(0, prev - PAGE_SIZE))}
                    >
                      <ChevronLeft size={14} aria-hidden="true" />
                      Anterior
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={offset + PAGE_SIZE >= total}
                      onClick={() => setOffset((prev) => prev + PAGE_SIZE)}
                    >
                      Siguiente
                      <ChevronRight size={14} aria-hidden="true" />
                    </Button>
                  </div>
                </div>
              )}
            </>
          )}
        </Card>
      )}

      {eventoSeleccionado && (
        <EventDetailModal
          eventId={eventoSeleccionado}
          puedeGestionar={puedeGestionar}
          usuarioId={usuarioId}
          onActualizado={cargar}
          onClose={() => setEventoSeleccionado(null)}
          onOpenIncident={onOpenIncident}
          onOpenProblem={onOpenProblem}
          onOpenRequests={onOpenRequests}
        />
      )}
    </div>
  )
}
