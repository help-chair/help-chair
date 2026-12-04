import { useCallback, useEffect, useRef, useState } from 'react'
import { Bell, Check, ExternalLink, RefreshCw } from 'lucide-react'
import { mensajeDeError } from '@/api/client'
import { listarNotificaciones, marcarNotificacionLeida, type EventNotification } from '@/api/events'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { ESTADO_LABEL, fechaHora } from './data'

interface EventNotificationsBellProps {
  /** Navega a la consola de Eventos cuando el usuario quiere revisar sus asignaciones. */
  onIrAEventos?: () => void
}

export function EventNotificationsBell({ onIrAEventos }: EventNotificationsBellProps) {
  const [abierto, setAbierto] = useState(false)
  const [notificaciones, setNotificaciones] = useState<EventNotification[]>([])
  const [cargando, setCargando] = useState(false)
  const [error, setError] = useState('')
  const [actualizandoId, setActualizandoId] = useState<string | null>(null)

  const contenedorRef = useRef<HTMLDivElement>(null)
  const botonRef = useRef<HTMLButtonElement>(null)

  const cargar = useCallback(async (silencioso = false) => {
    if (!silencioso) setCargando(true)
    setError('')
    try {
      const pagina = await listarNotificaciones()
      if (Array.isArray(pagina?.results)) {
        setNotificaciones(pagina.results)
      }
    } catch (err: unknown) {
      if (!silencioso) {
        setError(mensajeDeError(err, 'No se pudieron cargar las notificaciones de Eventos.'))
      }
    } finally {
      if (!silencioso) setCargando(false)
    }
  }, [])

  // Carga inicial silenciosa para mostrar el contador de no leídas sin molestar si Eventos está caído.
  useEffect(() => {
    void cargar(true)
  }, [cargar])

  useEffect(() => {
    if (!abierto) return
    void cargar(false)

    function onKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        setAbierto(false)
        botonRef.current?.focus()
      }
    }
    function onPointerDown(e: MouseEvent) {
      if (contenedorRef.current && !contenedorRef.current.contains(e.target as Node)) {
        setAbierto(false)
      }
    }
    document.addEventListener('keydown', onKeyDown)
    document.addEventListener('mousedown', onPointerDown)
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      document.removeEventListener('mousedown', onPointerDown)
    }
  }, [abierto, cargar])

  async function alternarLeida(notificacion: EventNotification) {
    const marcarComoLeida = notificacion.read_at === null
    setActualizandoId(notificacion.id)
    setError('')
    try {
      const actualizada = await marcarNotificacionLeida(notificacion.id, marcarComoLeida)
      setNotificaciones((prev) => prev.map((n) => (n.id === actualizada.id ? actualizada : n)))
    } catch (err: unknown) {
      setError(mensajeDeError(err, 'No se pudo actualizar la notificación.'))
    } finally {
      setActualizandoId(null)
    }
  }

  const noLeidas = notificaciones.filter((n) => n.read_at === null).length

  return (
    <div ref={contenedorRef} className="relative">
      <button
        ref={botonRef}
        type="button"
        aria-label={
          noLeidas > 0 ? `Notificaciones (${noLeidas} sin leer)` : 'Notificaciones de Eventos'
        }
        aria-haspopup="dialog"
        aria-expanded={abierto}
        onClick={() => setAbierto((v) => !v)}
        className="relative p-2 text-slate-600 hover:text-slate-800 hover:bg-surface-muted rounded-full transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <Bell size={18} aria-hidden="true" />
        {noLeidas > 0 && (
          <span
            aria-hidden="true"
            className="absolute -top-0.5 -right-0.5 min-w-[18px] h-[18px] px-1 rounded-full bg-red-600 text-white text-[10px] font-bold flex items-center justify-center ring-2 ring-white"
          >
            {noLeidas > 9 ? '9+' : noLeidas}
          </span>
        )}
      </button>

      {abierto && (
        <div
          role="dialog"
          aria-label="Notificaciones de Eventos"
          className="absolute right-0 mt-2 w-80 sm:w-96 max-w-[calc(100vw-2rem)] bg-white border border-border rounded-xl shadow-xl z-30 overflow-hidden"
        >
          <div className="px-4 py-3 border-b border-border flex items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold text-slate-900">Notificaciones de Eventos</h3>
              <p className="text-xs text-slate-600" aria-live="polite">
                {noLeidas > 0 ? `${noLeidas} sin leer` : 'Sin notificaciones pendientes'}
              </p>
            </div>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              aria-label="Actualizar notificaciones"
              onClick={() => void cargar(false)}
              disabled={cargando}
            >
              <RefreshCw size={14} className={cargando ? 'animate-spin' : ''} aria-hidden="true" />
            </Button>
          </div>

          <div className="max-h-80 overflow-y-auto divide-y divide-slate-100">
            {cargando && notificaciones.length === 0 && (
              <p role="status" className="px-4 py-6 text-xs text-slate-600 text-center">
                Cargando notificaciones…
              </p>
            )}

            {error && (
              <div role="alert" className="p-4 bg-red-50 text-red-700 text-xs space-y-2">
                <p>{error}</p>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => void cargar(false)}
                >
                  Reintentar
                </Button>
              </div>
            )}

            {!cargando && !error && notificaciones.length === 0 && (
              <p className="px-4 py-6 text-xs text-slate-600 text-center">
                No tienes notificaciones de eventos asignados.
              </p>
            )}

            {notificaciones.map((n) => {
              const sinLeer = n.read_at === null
              return (
                <div
                  key={n.id}
                  className={`px-4 py-3 text-xs space-y-1.5 ${sinLeer ? 'bg-indigo-50/40' : 'bg-white'}`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 min-w-0">
                      <Badge variant={sinLeer ? 'info' : 'outline'}>
                        {ESTADO_LABEL[n.state] ?? n.state}
                      </Badge>
                      <span className="font-mono text-slate-600 truncate" title={n.event_id}>
                        {n.event_id.slice(0, 8)}…
                      </span>
                    </div>
                    <span className="text-slate-600 shrink-0">{fechaHora(n.created_at)}</span>
                  </div>

                  <div className="text-slate-600 space-y-0.5">
                    <p>Respuesta SLA: {fechaHora(n.response_due_at)}</p>
                    <p>Resolución SLA: {fechaHora(n.resolution_due_at)}</p>
                  </div>

                  <div className="pt-1 flex items-center justify-end gap-2">
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      disabled={actualizandoId === n.id}
                      onClick={() => void alternarLeida(n)}
                    >
                      <Check size={14} aria-hidden="true" />
                      {sinLeer ? 'Marcar como leída' : 'Marcar como no leída'}
                    </Button>
                  </div>
                </div>
              )
            })}
          </div>

          {onIrAEventos && (
            <div className="px-4 py-2.5 border-t border-border bg-slate-50 flex justify-end">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => {
                  setAbierto(false)
                  onIrAEventos()
                }}
              >
                <ExternalLink size={14} aria-hidden="true" />
                Ir a Gestión de Eventos
              </Button>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
