import { useEffect, useRef, useState } from 'react'
import {
  AlertCircle,
  CheckCircle2,
  ClipboardList,
  Inbox,
  LayoutGrid,
  Loader2,
  RefreshCw,
  X,
  type LucideIcon,
} from 'lucide-react'
import { mensajeDeError } from '@/api/client'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import type { SurveyInput } from '@/components/closure/options'
import { cn } from '@/lib/utils'
import { CATALOG, displayId, isActive } from './data'
import { useRequests } from './useRequests'
import { RequestForm } from './RequestForm'
import { RequestList } from './RequestList'
import { RequestQueue } from './RequestQueue'
import { ServiceCatalog } from './ServiceCatalog'
import type { CatalogService, NewRequestInput, ServiceRequest } from './types'

type View =
  | { name: 'catalogo' }
  | { name: 'formulario'; service: CatalogService }
  | { name: 'mis-peticiones' }
  | { name: 'cola' }

interface RequestsPageProps {
  /** Muestra la cola de atención (para agentes y administradores). */
  puedeGestionar?: boolean
  /** ID del usuario en Accesos; se usa para filtrar las peticiones propias. */
  solicitanteId?: string
  /** Vista inicial al navegar desde otro módulo (p. ej. Eventos → Cola de atención). */
  initialView?: 'catalogo' | 'mis-peticiones' | 'cola'
}

type TabDef = {
  id: 'catalogo' | 'mis-peticiones' | 'cola'
  label: string
  icon: LucideIcon
  count?: number
}

/**
 * Módulo de Peticiones (Equipo 3 · Service Request Management).
 * Flujo B del prototipo: catálogo → formulario → la petición aparece en «Mis peticiones».
 * Las peticiones se cargan y persisten en services/requests (contracts/requests/openapi.yaml).
 * El catálogo de servicios sigue siendo estático: el contrato v1 no lo expone.
 */
export function RequestsPage({
  puedeGestionar = false,
  solicitanteId = '',
  initialView = 'catalogo',
}: RequestsPageProps) {
  const [view, setView] = useState<View>(() =>
    initialView === 'cola' && puedeGestionar
      ? { name: 'cola' }
      : initialView === 'mis-peticiones'
        ? { name: 'mis-peticiones' }
        : { name: 'catalogo' },
  )
  const [createdId, setCreatedId] = useState<string | null>(null)
  const [errorEnvio, setErrorEnvio] = useState<string | null>(null)
  const [notice, setNotice] = useState<{ requestId: string; message: string } | null>(null)
  const [colaAviso, setColaAviso] = useState<string | null>(null)
  const [busyQueueId, setBusyQueueId] = useState<string | null>(null)
  const topRef = useRef<HTMLDivElement>(null)

  const {
    carga,
    errorCarga,
    recargar,
    requests,
    enviar,
    responderEncuesta,
    reabrir,
    cancelar,
    aprobar,
    rechazar,
    atenderEnCola,
  } = useRequests(CATALOG, solicitanteId, puedeGestionar)

  useEffect(() => {
    if (initialView === 'cola' && puedeGestionar) setView({ name: 'cola' })
    else if (initialView === 'mis-peticiones') setView({ name: 'mis-peticiones' })
  }, [initialView, puedeGestionar])

  // Al cambiar de sección, vuelve arriba para que se vea el inicio (y el aviso de «¡Listo!»).
  useEffect(() => {
    topRef.current?.scrollIntoView?.({ block: 'start' })
  }, [view])

  const inProgress = requests.filter(isActive).length
  const awaitingApproval = requests.filter(
    (request) => request.status === 'nuevo' && request.approvalStatus === 'pendiente',
  ).length
  const resolved = requests.filter(
    (request) => request.status === 'resuelto' || request.status === 'cerrado',
  ).length

  function goTo(next: View) {
    setView(next)
    setNotice(null)
    setColaAviso(null)
    if (next.name !== 'mis-peticiones') setCreatedId(null)
    setErrorEnvio(null)
  }

  async function handleQueueApprove(request: ServiceRequest) {
    setErrorEnvio(null)
    setColaAviso(null)
    setBusyQueueId(request.id)
    try {
      await aprobar(request.id)
      setColaAviso(`Solicitud ${displayId(request.id)} aprobada.`)
    } catch (e: unknown) {
      setErrorEnvio(mensajeDeError(e, 'No se pudo aprobar la solicitud.'))
    } finally {
      setBusyQueueId(null)
    }
  }

  async function handleQueueReject(request: ServiceRequest, reason: string) {
    setErrorEnvio(null)
    setColaAviso(null)
    setBusyQueueId(request.id)
    try {
      await rechazar(request.id, reason)
      setColaAviso(`Solicitud ${displayId(request.id)} rechazada.`)
    } catch (e: unknown) {
      setErrorEnvio(mensajeDeError(e, 'No se pudo rechazar la solicitud.'))
    } finally {
      setBusyQueueId(null)
    }
  }

  async function handleQueueAttend(request: ServiceRequest, next: 'en_proceso' | 'resuelto') {
    setErrorEnvio(null)
    setColaAviso(null)
    setBusyQueueId(request.id)
    try {
      await atenderEnCola(request, next)
      setColaAviso(
        next === 'resuelto'
          ? `Petición ${displayId(request.id)} marcada como resuelta. El solicitante ya puede calificarla.`
          : `Petición ${displayId(request.id)} en atención.`,
      )
    } catch (e: unknown) {
      setErrorEnvio(mensajeDeError(e, 'No se pudo actualizar el estado de la petición.'))
    } finally {
      setBusyQueueId(null)
    }
  }

  async function handleSurvey(request: ServiceRequest, input: SurveyInput) {
    setErrorEnvio(null)
    try {
      const closes = await responderEncuesta(request, input)
      setNotice({
        requestId: request.id,
        message: closes
          ? '¡Gracias por tu calificación! Cerramos la petición.'
          : '¡Gracias por tu calificación! La guardamos en la petición.',
      })
    } catch (e: unknown) {
      setErrorEnvio(mensajeDeError(e, 'No se pudo guardar tu calificación.'))
    }
  }

  async function handleReopen(id: string) {
    setErrorEnvio(null)
    try {
      await reabrir(id)
      setNotice({
        requestId: id,
        message: 'Reabrimos la petición. Soporte la retomará y verás aquí su avance.',
      })
    } catch (e: unknown) {
      setErrorEnvio(mensajeDeError(e, 'No se pudo reabrir la petición.'))
    }
  }

  async function handleCancel(id: string, reason: string) {
    setErrorEnvio(null)
    try {
      await cancelar(id, reason)
      setNotice({
        requestId: id,
        message: 'Cancelaste la petición. Soporte ya no trabajará en ella.',
      })
    } catch (e: unknown) {
      setErrorEnvio(mensajeDeError(e, 'No se pudo cancelar la petición.'))
    }
  }

  async function handleSubmit(service: CatalogService, input: NewRequestInput) {
    setErrorEnvio(null)
    try {
      const nueva = await enviar(service, input)
      setCreatedId(nueva.id)
      setNotice(null)
      setView({ name: 'mis-peticiones' })
    } catch (e: unknown) {
      setErrorEnvio(mensajeDeError(e, 'No se pudo enviar la petición.'))
    }
  }

  const tabs: TabDef[] = [
    { id: 'catalogo', label: 'Catálogo de servicios', icon: LayoutGrid },
    { id: 'mis-peticiones', label: 'Mis peticiones', icon: ClipboardList, count: requests.length },
    ...(puedeGestionar
      ? ([
          { id: 'cola', label: 'Cola de atención', icon: Inbox, count: requests.length },
        ] as TabDef[])
      : []),
  ]
  const activeTab =
    view.name === 'mis-peticiones' ? 'mis-peticiones' : view.name === 'cola' ? 'cola' : 'catalogo'

  return (
    // `relative` mantiene los textos sr-only (posición absoluta) dentro del área con scroll.
    <div ref={topRef} className="relative mx-auto w-full max-w-7xl scroll-mt-16 space-y-6">
      {/* Bienvenida y resumen */}
      <Card className="flex flex-col gap-5 p-6 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex items-start gap-4">
          <span className="rounded-xl bg-itil-request p-3 text-white shadow-sm">
            <Inbox size={24} aria-hidden="true" />
          </span>
          <div className="space-y-1">
            <h3 className="text-xl font-bold text-slate-900">¿Qué necesitas hoy?</h3>
            <p className="max-w-xl text-sm text-slate-600">
              Elige un servicio del catálogo, llena el formulario y sigue el avance de tu petición
              en todo momento.
            </p>
          </div>
        </div>
        <dl aria-live="polite" className="grid grid-cols-1 gap-3 sm:grid-cols-3 lg:w-96">
          {[
            { label: 'En trámite', value: inProgress, tone: 'text-purple-700' },
            { label: 'Por aprobar', value: awaitingApproval, tone: 'text-amber-800' },
            { label: 'Resueltas', value: resolved, tone: 'text-emerald-700' },
          ].map((stat) => (
            <div key={stat.label} className="rounded-lg border border-border bg-slate-50 p-3">
              <dt className="text-xs font-medium text-slate-600">{stat.label}</dt>
              <dd className={cn('text-2xl font-bold', stat.tone)}>{stat.value}</dd>
            </div>
          ))}
        </dl>
      </Card>

      {/* Estado de carga / error del servicio */}
      {carga === 'cargando' && (
        <div role="status" className="flex items-center gap-2 text-sm text-slate-600">
          <Loader2 size={16} className="animate-spin" aria-hidden="true" />
          Cargando peticiones…
        </div>
      )}
      {carga === 'error' && (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700"
        >
          <AlertCircle size={18} className="shrink-0 mt-0.5" aria-hidden="true" />
          <p className="flex-1">{errorCarga}</p>
          <Button variant="ghost" size="sm" onClick={recargar} className="text-red-700">
            <RefreshCw size={14} aria-hidden="true" />
            Reintentar
          </Button>
        </div>
      )}
      {errorEnvio && (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700"
        >
          <AlertCircle size={18} className="shrink-0 mt-0.5" aria-hidden="true" />
          <p className="flex-1">{errorEnvio}</p>
        </div>
      )}

      {/* Navegación del módulo */}
      <nav
        aria-label="Secciones de Peticiones"
        className="flex w-full flex-wrap gap-1 rounded-lg border border-border bg-white p-1 shadow-sm sm:inline-flex sm:w-auto"
      >
        {tabs.map((tab) => {
          const active = activeTab === tab.id
          const Icon = tab.icon
          return (
            <Button
              key={tab.id}
              variant={active ? 'primary' : 'ghost'}
              size="sm"
              aria-current={active ? 'page' : undefined}
              onClick={() => goTo({ name: tab.id })}
              className="w-full justify-start sm:w-auto sm:justify-center"
            >
              <Icon size={16} aria-hidden="true" />
              {tab.label}
              {'count' in tab && (
                <span
                  className={cn(
                    'rounded-full px-1.5 text-xs',
                    // Blanco con texto índigo: 6.1:1 (con bg-white/20 el texto blanco quedaba en 4.1:1).
                    active ? 'bg-white text-primary' : 'bg-slate-100 text-slate-600',
                  )}
                >
                  {tab.count}
                </span>
              )}
            </Button>
          )
        })}
      </nav>

      {createdId && view.name === 'mis-peticiones' && (
        <div
          role="status"
          className="flex items-start gap-3 rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-700"
        >
          <CheckCircle2 size={20} aria-hidden="true" className="shrink-0" />
          <p className="flex-1">
            <strong>¡Listo! Tu petición fue enviada.</strong> Aquí puedes seguir su avance.
          </p>
          <button
            type="button"
            aria-label="Cerrar aviso"
            onClick={() => setCreatedId(null)}
            className="rounded p-0.5 hover:bg-emerald-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>
      )}

      {view.name === 'catalogo' && (
        <ServiceCatalog
          services={CATALOG}
          onSelect={(service) => goTo({ name: 'formulario', service })}
        />
      )}
      {view.name === 'formulario' && (
        <RequestForm
          key={view.service.id}
          service={view.service}
          onCancel={() => goTo({ name: 'catalogo' })}
          onSubmit={(input) => void handleSubmit(view.service, input)}
        />
      )}
      {view.name === 'mis-peticiones' && (
        <RequestList
          requests={requests}
          highlightId={createdId}
          notice={notice}
          onGoToCatalog={() => goTo({ name: 'catalogo' })}
          onAnswerSurvey={(id, input) => {
            const request = requests.find((item) => item.id === id)
            if (request) void handleSurvey(request, input)
          }}
          onReopen={(id) => void handleReopen(id)}
          onCancel={(id, reason) => void handleCancel(id, reason)}
        />
      )}
      {view.name === 'cola' && (
        <div className="space-y-4">
          {colaAviso && (
            <div
              role="status"
              className="flex items-center justify-between gap-3 rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-800"
            >
              <span>{colaAviso}</span>
              <button
                type="button"
                aria-label="Cerrar aviso"
                onClick={() => setColaAviso(null)}
                className="rounded p-0.5 hover:bg-emerald-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <X size={16} aria-hidden="true" />
              </button>
            </div>
          )}
          <RequestQueue
            requests={requests}
            busyId={busyQueueId}
            onApprove={handleQueueApprove}
            onReject={handleQueueReject}
            onAttend={handleQueueAttend}
          />
        </div>
      )}
    </div>
  )
}
