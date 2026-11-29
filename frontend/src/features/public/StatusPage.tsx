import { useEffect, useState } from 'react'
import { CheckCircle2, Circle, Loader2, XCircle } from 'lucide-react'
import { ApiError } from '@/api/client'
import { getCompanyStatus, type Estado, type EstadoEmpresa } from '@/api/public'
import { Link } from '@/components/Link'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { isTenantUrl } from '@/config/runtime'
import { navegador } from '@/lib/routing'
import { cn } from '@/lib/utils'
import { ctaClass } from './PublicLayout'
import { getTrackingToken } from './tracking'

/** Cada cuánto se consulta el estado mientras el alta avanza. */
export const POLL_MS = 3000
/** Tope de espera entre reintentos cuando el servicio no responde. */
const MAX_BACKOFF_MS = 30_000
/** Segundos antes de redirigir al enlace de activación (plan B sin SMTP). */
export const REDIRECT_SECONDS = 5

const FINAL = new Set<Estado>(['active', 'error', 'suspended'])

const MESSAGES: Record<Estado, string> = {
  pending_verification:
    'Te enviamos un correo de verificación. Ábrelo para que empecemos a crear tu help desk.',
  provisioning:
    'Estamos creando tu help desk. Esto toma unos minutos; puedes dejar esta página abierta.',
  active:
    'Tu help desk está listo. Revisa tu correo: te enviamos el enlace para activar tu cuenta.',
  suspended: 'Esta empresa está suspendida. Contacta a soporte.',
  error:
    'Algo salió mal al crear tu help desk. Nuestro equipo ya fue avisado y lo reintentará; vuelve a consultar esta página más tarde.',
}

type Paso = 'hecho' | 'actual' | 'pendiente' | 'fallo'

const PASOS = [
  'Registro recibido',
  'Correo verificado',
  'Creando tu help desk',
  'Listo para activar tu cuenta',
] as const

/** Estado de cada paso según el estado del alta. */
function pasosDe(estado: Estado): Paso[] {
  switch (estado) {
    case 'pending_verification':
      return ['hecho', 'actual', 'pendiente', 'pendiente']
    case 'provisioning':
      return ['hecho', 'hecho', 'actual', 'pendiente']
    case 'error':
      return ['hecho', 'hecho', 'fallo', 'pendiente']
    case 'active':
    case 'suspended':
      return ['hecho', 'hecho', 'hecho', 'hecho']
  }
}

const ICONO = { hecho: CheckCircle2, actual: Loader2, pendiente: Circle, fallo: XCircle }

type Conexion =
  { kind: 'ok' } | { kind: 'reintentando'; segundos: number } | { kind: 'no-encontrado' }

/** /estado/:id: progreso del alta. Solo funciona en el navegador que hizo el registro. */
export default function StatusPage({ id }: { id: string }) {
  const [status, setStatus] = useState<EstadoEmpresa | null>(null)
  const [conexion, setConexion] = useState<Conexion>({ kind: 'ok' })
  const token = getTrackingToken(id)

  useEffect(() => {
    if (!token) return
    let cancelled = false
    let timer: number | undefined
    let fallos = 0
    const tick = async () => {
      try {
        const s = await getCompanyStatus(id, token)
        if (cancelled) return
        fallos = 0
        setStatus(s)
        setConexion({ kind: 'ok' })
        if (!FINAL.has(s.status)) timer = window.setTimeout(tick, POLL_MS)
      } catch (e) {
        if (cancelled) return
        // 404: solicitud inexistente, eliminada (24 h sin verificar) o token incorrecto. No se reintenta.
        if (e instanceof ApiError && e.status === 404) {
          setConexion({ kind: 'no-encontrado' })
          return
        }
        fallos += 1
        const espera =
          e instanceof ApiError && e.retryAfter
            ? e.retryAfter * 1000
            : Math.min(POLL_MS * 2 ** fallos, MAX_BACKOFF_MS)
        setConexion({ kind: 'reintentando', segundos: Math.round(espera / 1000) })
        timer = window.setTimeout(tick, espera)
      }
    }
    void tick()
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [id, token])

  return (
    <div className="mx-auto max-w-xl">
      <Card>
        <CardHeader>
          <CardTitle>
            <h1 className="text-xl font-bold text-slate-900">Estado de tu registro</h1>
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-5">
          {!token ? (
            <p role="alert" className="text-sm text-slate-700">
              Abre esta página desde el mismo navegador donde hiciste el registro. Si ya verificaste
              tu correo, espera el mensaje con el enlace de activación.
            </p>
          ) : conexion.kind === 'no-encontrado' ? (
            <div className="space-y-4">
              <p
                role="alert"
                className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700"
              >
                No encontramos este registro. Si pasaron más de 24 horas sin verificar el correo, la
                solicitud se eliminó y el subdominio quedó libre: vuelve a registrar tu empresa.
              </p>
              <Link to="/registro" className={ctaClass}>
                Registrar mi empresa
              </Link>
            </div>
          ) : (
            <>
              {status ? (
                <Progreso estado={status.status} />
              ) : (
                <div aria-busy="true" className="space-y-3">
                  {PASOS.map((paso) => (
                    <div key={paso} className="h-6 animate-pulse rounded bg-slate-100" />
                  ))}
                </div>
              )}

              <div role="status" aria-live="polite" className="space-y-3">
                {!status && conexion.kind === 'ok' && (
                  <p className="text-sm text-slate-600">Consultando el estado…</p>
                )}
                {conexion.kind === 'reintentando' && (
                  <p className="text-sm text-amber-800">
                    No pudimos consultar el estado. Reintentando en {conexion.segundos} s…
                  </p>
                )}
                {status && (
                  <p
                    className={cn(
                      'text-sm',
                      status.status === 'error' || status.status === 'suspended'
                        ? 'font-medium text-red-700'
                        : 'text-slate-700',
                    )}
                  >
                    {status.message ?? MESSAGES[status.status]}
                  </p>
                )}
              </div>

              {status?.status === 'active' && <Destino status={status} />}
            </>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

/** Lista de pasos del alta con el actual marcado (`aria-current="step"`). */
function Progreso({ estado }: { estado: Estado }) {
  const pasos = pasosDe(estado)
  return (
    <ol className="space-y-3" aria-label="Avance del registro">
      {PASOS.map((nombre, i) => {
        const paso = pasos[i]
        const Icono = ICONO[paso]
        return (
          <li
            key={nombre}
            aria-current={paso === 'actual' ? 'step' : undefined}
            className="flex items-center gap-3 text-sm"
          >
            <Icono
              size={20}
              aria-hidden="true"
              className={cn(
                'shrink-0',
                paso === 'hecho' && 'text-emerald-700',
                paso === 'actual' && 'animate-spin text-primary',
                paso === 'pendiente' && 'text-slate-300',
                paso === 'fallo' && 'text-red-700',
              )}
            />
            <span
              className={cn(
                paso === 'pendiente' ? 'text-slate-500' : 'font-medium text-slate-800',
                paso === 'fallo' && 'text-red-700',
              )}
            >
              {nombre}
              <span className="sr-only">
                {paso === 'hecho'
                  ? ' (completado)'
                  : paso === 'actual'
                    ? ' (en curso)'
                    : paso === 'fallo'
                      ? ' (falló)'
                      : ' (pendiente)'}
              </span>
            </span>
          </li>
        )
      })}
    </ol>
  )
}

/**
 * Empresa activa: con el plan B (sin SMTP) redirige sola al enlace de activación del subdominio;
 * en operación normal el enlace llega por correo y aquí se ofrece ir al help desk.
 * Solo se redirige a URLs del propio dominio (`<subdominio>.<BASE_DOMAIN>`).
 */
function Destino({ status }: { status: EstadoEmpresa }) {
  const activacion =
    status.activation_link && isTenantUrl(status.activation_link) ? status.activation_link : null
  const helpDesk = status.url && isTenantUrl(status.url) ? status.url : null
  const [segundos, setSegundos] = useState(REDIRECT_SECONDS)
  const [cancelado, setCancelado] = useState(false)

  useEffect(() => {
    if (!activacion || cancelado) return
    if (segundos === 0) {
      navegador.abrir(activacion)
      return
    }
    const timer = window.setTimeout(() => setSegundos((s) => s - 1), 1000)
    return () => window.clearTimeout(timer)
  }, [activacion, cancelado, segundos])

  if (activacion) {
    return (
      <div className="space-y-3 rounded-lg border border-emerald-200 bg-emerald-50 p-4">
        <p className="text-sm text-emerald-800">
          {cancelado
            ? 'Este enlace solo se muestra una vez: úsalo ahora para definir tu contraseña.'
            : `Te llevaremos a tu help desk para activar tu cuenta en ${segundos} s.`}
        </p>
        <div className="flex flex-wrap gap-2">
          <a href={activacion} className={ctaClass}>
            Activar mi cuenta ahora
          </a>
          {!cancelado && (
            <Button variant="outline" onClick={() => setCancelado(true)}>
              Quedarme aquí
            </Button>
          )}
        </div>
      </div>
    )
  }

  if (!helpDesk) return null
  return (
    <div className="space-y-3 rounded-lg border border-blue-200 bg-blue-50 p-4">
      <p className="text-sm text-blue-700">
        Tu help desk vive en <strong>{new URL(helpDesk).host}</strong>. Primero activa tu cuenta con
        el enlace del correo; después entra con tu correo y tu contraseña.
      </p>
      <a href={helpDesk} className={ctaClass}>
        Ir a mi help desk
      </a>
      <p className="text-xs text-slate-500">¿No llegó el correo? Revisa tu carpeta de spam.</p>
    </div>
  )
}
