import { useCallback, useEffect, useRef, useState } from 'react'
import { X } from 'lucide-react'
import { mensajeDeError } from '@/api/client'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { cargarDetalleEvento } from './api'
import {
  CATEGORIA_LABEL,
  CIERRE_LABEL,
  DESTINO_LABEL,
  ESTADO_LABEL,
  IMPACTO_URGENCIA_LABEL,
  IMPORTANCIA_SERVICIO_LABEL,
  TIPO_BADGE,
  TIPO_LABEL,
  fechaHora,
} from './data'
import type { EventDetail } from './types'

interface EventDetailModalProps {
  eventId: string
  onClose: () => void
}

export function EventDetailModal({ eventId, onClose }: EventDetailModalProps) {
  const [detalle, setDetalle] = useState<EventDetail | null>(null)
  const [cargando, setCargando] = useState(true)
  const [error, setError] = useState('')
  const dialogRef = useRef<HTMLDivElement>(null)

  const cargar = useCallback(() => {
    setCargando(true)
    setError('')
    cargarDetalleEvento(eventId).then(
      (data) => {
        setDetalle(data)
        setCargando(false)
      },
      (err: unknown) => {
        setError(mensajeDeError(err, 'No se pudo cargar el detalle del evento.'))
        setCargando(false)
      },
    )
  }, [eventId])

  useEffect(() => {
    cargar()
  }, [cargar])

  useEffect(() => {
    const previo = document.activeElement instanceof HTMLElement ? document.activeElement : null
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
      previo?.focus()
    }
  }, [onClose])

  const tienePayload = detalle && Object.keys(detalle.payload ?? {}).length > 0

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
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

              <div className="rounded-lg bg-slate-50 border border-border p-4">
                <p className="text-xs font-semibold uppercase text-slate-600 mb-1">Mensaje</p>
                <p className="text-slate-800 whitespace-pre-wrap">{detalle.message}</p>
              </div>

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
    </div>
  )
}
