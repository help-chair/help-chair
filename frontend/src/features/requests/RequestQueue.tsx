import { useId, useState } from 'react'
import {
  Building2,
  CalendarDays,
  Check,
  CheckCircle2,
  ClipboardList,
  Play,
  Search,
  User,
  XCircle,
} from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Field, Input, Textarea } from '@/components/ui/form'
import { Modal } from '@/components/ui/modal'
import { ESCRITORIO, useMediaQuery } from '@/lib/useMediaQuery'
import {
  APPROVAL_BADGE,
  REQUEST_STATES,
  displayId,
  displayUser,
  formatDate,
  getCategory,
  getStatus,
} from './data'
import type { RequestStatus, ServiceRequest } from './types'

interface RequestQueueProps {
  requests: ServiceRequest[]
  busyId?: string | null
  onApprove?: (request: ServiceRequest) => void | Promise<void>
  onReject?: (request: ServiceRequest, reason: string) => void | Promise<void>
  onAttend?: (request: ServiceRequest, next: 'en_proceso' | 'resuelto') => void | Promise<void>
}

const FILTROS: { id: RequestStatus | 'todas'; label: string }[] = [
  { id: 'todas', label: 'Todas' },
  ...REQUEST_STATES.map((state) => ({ id: state.id, label: state.label })),
]

/**
 * Bandeja de atención de Peticiones (solo lectura) para agentes y administradores:
 * todas las peticiones de la empresa, filtrables por estado y por texto.
 * En escritorio es una tabla; debajo de 1024 px, una lista de tarjetas (mismos datos).
 */
export function RequestQueue({
  requests,
  busyId = null,
  onApprove,
  onReject,
  onAttend,
}: RequestQueueProps) {
  const [status, setStatus] = useState<RequestStatus | 'todas'>('todas')
  const [search, setSearch] = useState('')
  const [rechazando, setRechazando] = useState<ServiceRequest | null>(null)
  const [motivoRechazo, setMotivoRechazo] = useState('')
  const [errorMotivo, setErrorMotivo] = useState('')
  const motivoId = useId()
  const esEscritorio = useMediaQuery(ESCRITORIO)
  const tieneAcciones = Boolean(onApprove || onReject || onAttend)

  const filtradas = requests.filter((request) => {
    const coincideEstado = status === 'todas' || request.status === status
    const texto = search.trim().toLowerCase()
    const coincideBusqueda =
      !texto ||
      displayId(request.id).toLowerCase().includes(texto) ||
      request.id.toLowerCase().includes(texto) ||
      request.serviceName.toLowerCase().includes(texto) ||
      request.requester.toLowerCase().includes(texto) ||
      request.department.toLowerCase().includes(texto)
    return coincideEstado && coincideBusqueda
  })

  return (
    <section aria-labelledby="cola-titulo" className="space-y-4">
      <div>
        <h3 id="cola-titulo" className="text-base font-semibold text-slate-800">
          Cola de atención
        </h3>
        <p className="text-sm text-slate-600">
          Todas las peticiones de la empresa, de la más reciente a la más antigua.
        </p>
      </div>

      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div role="group" aria-label="Filtrar por estado" className="flex flex-wrap gap-2">
          {FILTROS.map((filtro) => (
            <Button
              key={filtro.id}
              variant={status === filtro.id ? 'primary' : 'ghost'}
              size="sm"
              aria-pressed={status === filtro.id}
              onClick={() => setStatus(filtro.id)}
            >
              {filtro.label}
            </Button>
          ))}
        </div>
        <div className="relative w-full lg:max-w-sm">
          <Search
            size={16}
            className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-600"
            aria-hidden="true"
          />
          <Input
            type="search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Buscar por folio, servicio, solicitante o departamento…"
            aria-label="Buscar en la cola"
            className="pl-9"
          />
        </div>
      </div>

      <p aria-live="polite" className="text-xs font-medium text-slate-600">
        {filtradas.length === 1 ? '1 petición' : `${filtradas.length} peticiones`}
        {filtradas.length !== requests.length && ` de ${requests.length}`}
      </p>

      {filtradas.length === 0 ? (
        <Card className="flex flex-col items-center gap-2 p-10 text-center">
          <ClipboardList size={24} className="text-slate-600" aria-hidden="true" />
          <p className="text-sm font-semibold text-slate-800">No hay peticiones en esta cola</p>
          <p className="text-sm text-slate-600">Ajusta los filtros o la búsqueda.</p>
        </Card>
      ) : esEscritorio ? (
        <QueueTable
          requests={filtradas}
          busyId={busyId}
          tieneAcciones={tieneAcciones}
          onApprove={onApprove}
          onOpenReject={(req) => {
            setRechazando(req)
            setMotivoRechazo('')
            setErrorMotivo('')
          }}
          onAttend={onAttend}
        />
      ) : (
        <QueueCards
          requests={filtradas}
          busyId={busyId}
          tieneAcciones={tieneAcciones}
          onApprove={onApprove}
          onOpenReject={(req) => {
            setRechazando(req)
            setMotivoRechazo('')
            setErrorMotivo('')
          }}
          onAttend={onAttend}
        />
      )}

      <Modal
        open={rechazando !== null}
        onClose={() => setRechazando(null)}
        title="Rechazar solicitud"
        description={
          rechazando ? `${displayId(rechazando.id)} · ${rechazando.serviceName}` : undefined
        }
      >
        <form
          className="flex min-h-0 flex-1 flex-col"
          onSubmit={(e) => {
            e.preventDefault()
            if (!rechazando || !onReject) return
            if (!motivoRechazo.trim()) {
              setErrorMotivo('Indica el motivo del rechazo.')
              return
            }
            const objetivo = rechazando
            const motivo = motivoRechazo.trim()
            setRechazando(null)
            void onReject(objetivo, motivo)
          }}
        >
          <div className="space-y-4 overflow-y-auto p-5 sm:p-6">
            <Field label="Motivo del rechazo" htmlFor={motivoId} required error={errorMotivo}>
              <Textarea
                id={motivoId}
                rows={3}
                maxLength={255}
                data-autofocus
                value={motivoRechazo}
                invalid={Boolean(errorMotivo)}
                aria-describedby={errorMotivo ? `${motivoId}-description` : undefined}
                placeholder="Explica por qué no procede esta solicitud…"
                onChange={(e) => {
                  setMotivoRechazo(e.target.value)
                  if (errorMotivo) setErrorMotivo('')
                }}
              />
            </Field>
          </div>
          <div className="flex flex-col-reverse gap-3 border-t border-border/50 p-5 sm:flex-row sm:justify-end">
            <Button type="button" variant="outline" onClick={() => setRechazando(null)}>
              Cancelar
            </Button>
            <Button type="submit" variant="danger">
              Confirmar rechazo
            </Button>
          </div>
        </form>
      </Modal>
    </section>
  )
}

function StatusBadges({ request }: { request: ServiceRequest }) {
  const estado = getStatus(request.status)
  const aprobacion = APPROVAL_BADGE[request.approvalStatus]
  return (
    <div className="flex flex-wrap gap-1.5">
      <Badge variant={estado.badge}>{estado.label}</Badge>
      {aprobacion && <Badge variant={aprobacion.variant}>{aprobacion.label}</Badge>}
    </div>
  )
}

interface QueueItemsProps {
  requests: ServiceRequest[]
  busyId: string | null
  tieneAcciones: boolean
  onApprove?: (request: ServiceRequest) => void | Promise<void>
  onOpenReject: (request: ServiceRequest) => void
  onAttend?: (request: ServiceRequest, next: 'en_proceso' | 'resuelto') => void | Promise<void>
}

function QueueActions({
  request,
  busyId,
  onApprove,
  onOpenReject,
  onAttend,
}: Omit<QueueItemsProps, 'requests' | 'tieneAcciones'> & { request: ServiceRequest }) {
  const ocupado = busyId === request.id
  const folio = displayId(request.id)
  const esperaAprobacion = request.status === 'nuevo' && request.approvalStatus === 'pendiente'

  if (
    request.status === 'resuelto' ||
    request.status === 'cerrado' ||
    request.status === 'cancelado'
  ) {
    return <span className="text-xs text-slate-600">Finalizada</span>
  }

  if (esperaAprobacion) {
    return (
      <div className="flex flex-wrap items-center justify-end gap-1.5">
        {onApprove && (
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={ocupado}
            aria-label={`Aprobar ${folio}`}
            onClick={() => void onApprove(request)}
          >
            <Check size={14} aria-hidden="true" />
            Aprobar
          </Button>
        )}
        {onOpenReject && (
          <Button
            type="button"
            size="sm"
            variant="ghost"
            disabled={ocupado}
            aria-label={`Rechazar ${folio}`}
            onClick={() => onOpenReject(request)}
          >
            <XCircle size={14} aria-hidden="true" />
            Rechazar
          </Button>
        )}
      </div>
    )
  }

  if (!onAttend) return null

  if (
    request.status === 'nuevo' ||
    request.status === 'asignado' ||
    request.status === 'reabierto'
  ) {
    return (
      <Button
        type="button"
        size="sm"
        variant="outline"
        disabled={ocupado}
        aria-label={`Atender ${folio}`}
        onClick={() => void onAttend(request, 'en_proceso')}
      >
        <Play size={14} aria-hidden="true" />
        Atender
      </Button>
    )
  }

  if (request.status === 'en_proceso') {
    return (
      <Button
        type="button"
        size="sm"
        variant="primary"
        disabled={ocupado}
        aria-label={`Resolver ${folio}`}
        onClick={() => void onAttend(request, 'resuelto')}
      >
        <CheckCircle2 size={14} aria-hidden="true" />
        Resolver
      </Button>
    )
  }

  return null
}

function QueueTable({
  requests,
  busyId,
  tieneAcciones,
  onApprove,
  onOpenReject,
  onAttend,
}: QueueItemsProps) {
  return (
    <Card className="overflow-hidden">
      <div className="overflow-x-auto">
        <table
          aria-label="Cola de atención de peticiones"
          className="w-full min-w-[640px] text-left text-sm"
        >
          <thead className="border-b border-border bg-slate-50 text-xs uppercase text-slate-600">
            <tr>
              <th scope="col" className="px-6 py-3 font-semibold">
                Folio
              </th>
              <th scope="col" className="px-6 py-3 font-semibold">
                Servicio
              </th>
              <th scope="col" className="px-6 py-3 font-semibold">
                Solicitante
              </th>
              <th scope="col" className="px-6 py-3 font-semibold">
                Departamento
              </th>
              <th scope="col" className="px-6 py-3 font-semibold">
                Fecha
              </th>
              <th scope="col" className="px-6 py-3 font-semibold">
                Estado
              </th>
              {tieneAcciones && (
                <th scope="col" className="px-6 py-3 font-semibold text-right">
                  Acciones
                </th>
              )}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {requests.map((request) => (
              <tr key={request.id} className="transition-colors hover:bg-slate-50/80">
                <td
                  className="whitespace-nowrap px-6 py-3 font-mono text-xs font-semibold text-slate-600"
                  title={request.id}
                >
                  {displayId(request.id)}
                </td>
                <td className="px-6 py-3">
                  <p className="font-medium text-slate-800">{request.serviceName}</p>
                  <p className="text-xs text-slate-600">{getCategory(request.category).label}</p>
                </td>
                <td className="px-6 py-3 text-slate-600" title={request.requester}>
                  {displayUser(request.requester)}
                </td>
                <td className="px-6 py-3 text-slate-600">
                  {request.department || (
                    <>
                      <span aria-hidden="true">—</span>
                      <span className="sr-only">Sin departamento</span>
                    </>
                  )}
                </td>
                <td className="whitespace-nowrap px-6 py-3 text-xs text-slate-600">
                  {formatDate(request.createdAt)}
                </td>
                <td className="px-6 py-3">
                  <StatusBadges request={request} />
                </td>
                {tieneAcciones && (
                  <td className="whitespace-nowrap px-6 py-3 text-right">
                    <QueueActions
                      request={request}
                      busyId={busyId}
                      onApprove={onApprove}
                      onOpenReject={onOpenReject}
                      onAttend={onAttend}
                    />
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  )
}

function QueueCards({
  requests,
  busyId,
  tieneAcciones,
  onApprove,
  onOpenReject,
  onAttend,
}: QueueItemsProps) {
  return (
    <ul aria-label="Cola de atención de peticiones" className="space-y-3">
      {requests.map((request) => (
        <li key={request.id}>
          <Card className="space-y-3 p-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0">
                <p className="font-mono text-xs font-semibold text-slate-600" title={request.id}>
                  {displayId(request.id)}
                </p>
                <p className="font-medium text-slate-800">{request.serviceName}</p>
                <p className="text-xs text-slate-600">{getCategory(request.category).label}</p>
              </div>
              <StatusBadges request={request} />
            </div>
            <dl className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-600">
              <div className="flex items-center gap-1.5">
                <dt>
                  <User size={14} aria-hidden="true" />
                  <span className="sr-only">Solicitante</span>
                </dt>
                <dd title={request.requester}>{displayUser(request.requester)}</dd>
              </div>
              {request.department && (
                <div className="flex items-center gap-1.5">
                  <dt>
                    <Building2 size={14} aria-hidden="true" />
                    <span className="sr-only">Departamento</span>
                  </dt>
                  <dd>{request.department}</dd>
                </div>
              )}
              <div className="flex items-center gap-1.5">
                <dt>
                  <CalendarDays size={14} aria-hidden="true" />
                  <span className="sr-only">Fecha de registro</span>
                </dt>
                <dd>{formatDate(request.createdAt)}</dd>
              </div>
            </dl>
            {tieneAcciones && (
              <div className="flex justify-end border-t border-border/50 pt-2">
                <QueueActions
                  request={request}
                  busyId={busyId}
                  onApprove={onApprove}
                  onOpenReject={onOpenReject}
                  onAttend={onAttend}
                />
              </div>
            )}
          </Card>
        </li>
      ))}
    </ul>
  )
}
