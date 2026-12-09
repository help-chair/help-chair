import { useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  Circle,
  Copy,
  Loader2,
  RefreshCw,
  XCircle,
} from 'lucide-react'
import { ApiError } from '@/api/client'
import {
  getCompanyStatus,
  type Estado,
  type EstadoEmpresa,
  type PasoAprovisionamiento,
} from '@/api/public'
import { Link } from '@/components/Link'
import { Badge, type BadgeProps } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader } from '@/components/ui/card'
import { getRuntimeConfig, isTenantUrl } from '@/config/runtime'
import { navegador } from '@/lib/routing'
import { cn } from '@/lib/utils'
import { ctaClass } from './PublicLayout'
import { getTrackingToken } from './tracking'

/** Cada cuánto se consulta el estado mientras el alta avanza. */
export const POLL_MS = 3000
/** Con `error` se sigue consultando, más despacio: Plataforma reintenta a mano y la página se entera sola. */
export const POLL_ERROR_MS = 30_000
/** Tope de espera entre reintentos cuando el servicio no responde. */
const MAX_BACKOFF_MS = 30_000
/** Segundos antes de redirigir al enlace de activación (plan B sin SMTP). */
export const REDIRECT_SECONDS = 5
/** Si el aprovisionamiento pasa de este tiempo, se avisa que tarda más de lo normal. */
export const LIMITE_APROVISIONAMIENTO_MS = 10 * 60_000

/** Estados finales: ya no cambian solos. */
const FINAL = new Set<Estado>(['active', 'suspended'])

const MESSAGES: Record<Estado, string> = {
  pending_verification:
    'Te enviamos un correo de verificación. Ábrelo para que empecemos a crear tu help desk.',
  provisioning:
    'Estamos creando tu help desk. Esto toma unos minutos; puedes dejar esta página abierta.',
  active:
    'Tu help desk está listo. Revisa tu correo: te enviamos el enlace para activar tu cuenta.',
  suspended: 'Esta empresa está suspendida. Contacta a soporte.',
  error:
    'Algo salió mal al crear tu help desk. Nuestro equipo ya fue avisado y lo reintentará; esta página se actualiza sola.',
}

/** Estado del alta con el vocabulario de la pantalla (pendiente, aprovisionando, listo, error). */
const ESTADO_UI: Record<Estado, { label: string; variant: NonNullable<BadgeProps['variant']> }> = {
  pending_verification: { label: 'Pendiente', variant: 'warning' },
  provisioning: { label: 'Aprovisionando', variant: 'info' },
  active: { label: 'Listo', variant: 'success' },
  error: { label: 'Error', variant: 'exception' },
  suspended: { label: 'Suspendida', variant: 'default' },
}

/** Avance de la barra: clases fijas de Tailwind (sin estilos en línea). */
const AVANCE: Record<Estado, { porcentaje: number; ancho: string; color: string }> = {
  pending_verification: { porcentaje: 25, ancho: 'w-1/4', color: 'bg-itil-warning' },
  provisioning: { porcentaje: 60, ancho: 'w-3/5', color: 'bg-itil-info' },
  active: { porcentaje: 100, ancho: 'w-full', color: 'bg-itil-success' },
  error: { porcentaje: 60, ancho: 'w-3/5', color: 'bg-itil-exception' },
  suspended: { porcentaje: 100, ancho: 'w-full', color: 'bg-slate-400' },
}

type Paso = 'hecho' | 'actual' | 'pendiente' | 'fallo'

const PASOS = [
  'Registro recibido',
  'Correo verificado',
  'Creando tu help desk',
  'Listo para activar tu cuenta',
] as const

/** Lo que hace el aprovisionador en «Creando tu help desk» (docs/ARCHITECTURE.md). */
const SUBPASOS: readonly { clave: PasoAprovisionamiento; nombre: string }[] = [
  { clave: 'databases', nombre: 'Bases de datos' },
  { clave: 'services', nombre: 'Servicios del help desk' },
  { clave: 'admin_user', nombre: 'Cuenta del administrador inicial' },
]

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

const TEXTO_PASO: Record<Paso, string> = {
  hecho: ' (completado)',
  actual: ' (en curso)',
  pendiente: ' (pendiente)',
  fallo: ' (falló)',
}

type Conexion =
  { kind: 'ok' } | { kind: 'reintentando'; segundos: number } | { kind: 'no-encontrado' }

/**
 * Consulta el estado del alta (`GET /companies/{id}/status`) en tiempo real:
 * cada 3 s mientras avanza, cada 30 s si quedó en `error` y nunca más si está lista o suspendida.
 * Con la pestaña oculta no consulta; al volver, consulta de inmediato.
 */
function useEstadoAlta(id: string, token: string | null) {
  const [status, setStatus] = useState<EstadoEmpresa | null>(null)
  const [conexion, setConexion] = useState<Conexion>({ kind: 'ok' })
  const [actualizadoEn, setActualizadoEn] = useState<number | null>(null)
  /** Desde cuándo la página ve el estado actual (para el aviso de demora). */
  const [estadoDesde, setEstadoDesde] = useState<number | null>(null)
  const consultarRef = useRef<() => void>(() => undefined)

  useEffect(() => {
    if (!token) return
    const tokenSeguimiento = token
    let cancelado = false
    let enCurso = false
    let timer: number | undefined
    let fallos = 0
    let ultimo: Estado | null = null

    const programar = (ms: number) => {
      window.clearTimeout(timer)
      timer = window.setTimeout(() => void consultar(), ms)
    }

    async function consultar() {
      if (cancelado || enCurso || document.visibilityState === 'hidden') return
      enCurso = true
      try {
        const s = await getCompanyStatus(id, tokenSeguimiento)
        if (cancelado) return
        fallos = 0
        setStatus(s)
        setConexion({ kind: 'ok' })
        setActualizadoEn(Date.now())
        if (s.status !== ultimo) {
          ultimo = s.status
          setEstadoDesde(Date.now())
        }
        if (s.status === 'error') programar(POLL_ERROR_MS)
        else if (!FINAL.has(s.status)) programar(POLL_MS)
      } catch (e) {
        if (cancelado) return
        // 401/403/404: solicitud inexistente, eliminada (24 h sin verificar) o token incorrecto. No se reintenta.
        if (e instanceof ApiError && (e.status === 404 || e.status === 403 || e.status === 401)) {
          setConexion({ kind: 'no-encontrado' })
          return
        }
        fallos += 1
        const espera =
          e instanceof ApiError && e.retryAfter
            ? e.retryAfter * 1000
            : Math.min(POLL_MS * 2 ** fallos, MAX_BACKOFF_MS)
        setConexion({ kind: 'reintentando', segundos: Math.round(espera / 1000) })
        programar(espera)
      } finally {
        enCurso = false
      }
    }

    const alCambiarVisibilidad = () => {
      if (document.visibilityState === 'visible' && !(ultimo && FINAL.has(ultimo))) {
        void consultar()
      }
    }
    document.addEventListener('visibilitychange', alCambiarVisibilidad)
    consultarRef.current = () => {
      window.clearTimeout(timer)
      void consultar()
    }
    void consultar()
    return () => {
      cancelado = true
      window.clearTimeout(timer)
      document.removeEventListener('visibilitychange', alCambiarVisibilidad)
    }
  }, [id, token])

  return {
    status,
    conexion,
    actualizadoEn,
    estadoDesde,
    consultarAhora: () => consultarRef.current(),
  }
}

/** Hora actual que se renueva sola, para «hace X s» y el aviso de demora. */
function useAhora(intervaloMs = 10_000) {
  const [ahora, setAhora] = useState(() => Date.now())
  useEffect(() => {
    const timer = window.setInterval(() => setAhora(Date.now()), intervaloMs)
    return () => window.clearInterval(timer)
  }, [intervaloMs])
  return ahora
}

function hace(ms: number) {
  const segundos = Math.max(0, Math.round(ms / 1000))
  if (segundos < 60) return `hace ${segundos} s`
  return `hace ${Math.floor(segundos / 60)} min`
}

/** /estado/:id: progreso del alta en tiempo real. Solo funciona en el navegador que hizo el registro. */
export default function StatusPage({ id }: { id: string }) {
  const token = getTrackingToken(id)
  const { status, conexion, actualizadoEn, estadoDesde, consultarAhora } = useEstadoAlta(id, token)
  const ahora = useAhora()
  const demorado =
    status?.status === 'provisioning' &&
    estadoDesde !== null &&
    ahora - estadoDesde > LIMITE_APROVISIONAMIENTO_MS

  return (
    <div className="mx-auto max-w-xl">
      <Card>
        <CardHeader>
          <h1 className="text-xl font-bold leading-none tracking-tight text-slate-900">
            Estado de tu registro
          </h1>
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
                <>
                  <Encabezado status={status} />
                  <BarraDeAvance estado={status.status} subpaso={status.provisioning_step} />
                  <Progreso estado={status.status} subpaso={status.provisioning_step} />
                </>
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
                {status && status.status !== 'error' && (
                  <p
                    className={cn(
                      'text-sm',
                      status.status === 'suspended' ? 'font-medium text-red-700' : 'text-slate-700',
                    )}
                  >
                    {status.message ?? MESSAGES[status.status]}
                  </p>
                )}
                {demorado && (
                  <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
                    <AlertTriangle size={16} aria-hidden="true" className="mt-0.5 shrink-0" />
                    <p>
                      Tu help desk está tardando más de lo normal. No hace falta que hagas nada:
                      seguimos consultando. Si pasa mucho tiempo, contacta a soporte con tu folio{' '}
                      <span className="font-mono">{id}</span>.
                    </p>
                  </div>
                )}
              </div>

              {status?.status === 'error' && <ErrorDeAprovisionamiento id={id} status={status} />}
              {status?.status === 'active' && <Destino status={status} />}

              {status && (
                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3 text-xs text-slate-600">
                  <span>
                    {actualizadoEn
                      ? `Última actualización ${hace(ahora - actualizadoEn)}`
                      : 'Sin actualizar'}
                  </span>
                  {!FINAL.has(status.status) && (
                    <Button variant="ghost" size="sm" onClick={consultarAhora}>
                      <RefreshCw size={16} aria-hidden="true" />
                      Consultar ahora
                    </Button>
                  )}
                </div>
              )}
            </>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

/** Subdominio de la empresa y estado del alta con el vocabulario de la pantalla. */
function Encabezado({ status }: { status: EstadoEmpresa }) {
  const estado = ESTADO_UI[status.status]
  return (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <p className="text-sm text-slate-600">
        <span className="font-medium text-slate-800">
          {status.subdomain}.{getRuntimeConfig().baseDomain}
        </span>
      </p>
      <Badge variant={estado.variant}>{estado.label}</Badge>
    </div>
  )
}

const AVANCE_SUBPASO: Record<PasoAprovisionamiento, { porcentaje: number; ancho: string }> = {
  databases: { porcentaje: 45, ancho: 'w-2/5' },
  services: { porcentaje: 65, ancho: 'w-2/3' },
  admin_user: { porcentaje: 85, ancho: 'w-5/6' },
}

/** Barra con el avance del alta (`role="progressbar"`). */
function BarraDeAvance({
  estado,
  subpaso,
}: {
  estado: Estado
  subpaso?: PasoAprovisionamiento | null
}) {
  const base = AVANCE[estado]
  const detalle =
    (estado === 'provisioning' || estado === 'error') && subpaso ? AVANCE_SUBPASO[subpaso] : null
  const porcentaje = detalle?.porcentaje ?? base.porcentaje
  const ancho = detalle?.ancho ?? base.ancho
  return (
    <div className="space-y-1.5">
      <div className="flex justify-between text-xs font-medium text-slate-600">
        <span>Avance</span>
        <span>{porcentaje} %</span>
      </div>
      <div
        role="progressbar"
        aria-label="Avance del alta"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={porcentaje}
        aria-valuetext={`${ESTADO_UI[estado].label}: ${porcentaje} %`}
        className="h-2 w-full overflow-hidden rounded-full bg-slate-100"
      >
        <div
          className={cn(
            'h-full rounded-full transition-all duration-500',
            ancho,
            base.color,
            estado === 'provisioning' && 'animate-pulse',
          )}
        />
      </div>
    </div>
  )
}

/** Lista de pasos del alta con el actual marcado (`aria-current="step"`). */
function Progreso({ estado, subpaso }: { estado: Estado; subpaso?: PasoAprovisionamiento | null }) {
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
            className="text-sm"
          >
            <div className="flex items-center gap-3">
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
                  paso === 'pendiente' ? 'text-slate-600' : 'font-medium text-slate-800',
                  paso === 'fallo' && 'text-red-700',
                )}
              >
                {nombre}
                <span className="sr-only">{TEXTO_PASO[paso]}</span>
              </span>
            </div>
            {nombre === 'Creando tu help desk' && <Subpasos paso={paso} subpaso={subpaso} />}
          </li>
        )
      })}
    </ol>
  )
}

function estadoDeSubpaso(paso: Paso, indice: number, indiceActual: number): Paso | null {
  if (paso === 'hecho') return 'hecho'
  if (indiceActual < 0) return null
  if (indice < indiceActual) return 'hecho'
  if (indice === indiceActual) return paso === 'fallo' ? 'fallo' : 'actual'
  return 'pendiente'
}

/**
 * Qué incluye «Creando tu help desk». Si el gateway informa `provisioning_step`,
 * marca en tiempo real cuál sub-paso va en curso o falló; si no, muestra la lista general.
 */
function Subpasos({ paso, subpaso }: { paso: Paso; subpaso?: PasoAprovisionamiento | null }) {
  const indiceActual = subpaso ? SUBPASOS.findIndex((s) => s.clave === subpaso) : -1
  return (
    <ul aria-label="Qué incluye este paso" className="ml-8 mt-2 space-y-1 text-xs text-slate-600">
      {SUBPASOS.map(({ clave, nombre }, idx) => {
        const estadoSub = estadoDeSubpaso(paso, idx, indiceActual)
        return (
          <li
            key={clave}
            aria-current={estadoSub === 'actual' ? 'step' : undefined}
            className={cn(
              'flex items-center gap-2',
              estadoSub === 'actual' && 'font-medium text-slate-800',
              estadoSub === 'fallo' && 'font-medium text-red-700',
            )}
          >
            {estadoSub === 'hecho' ? (
              <CheckCircle2 size={14} aria-hidden="true" className="text-emerald-700" />
            ) : estadoSub === 'actual' ? (
              <Loader2 size={14} aria-hidden="true" className="animate-spin text-primary" />
            ) : estadoSub === 'fallo' ? (
              <XCircle size={14} aria-hidden="true" className="text-red-700" />
            ) : (
              <Circle
                size={8}
                aria-hidden="true"
                className="mx-[3px] fill-current text-slate-300"
              />
            )}
            {nombre}
            {estadoSub && <span className="sr-only">{TEXTO_PASO[estadoSub]}</span>}
          </li>
        )
      })}
      {paso === 'actual' && indiceActual < 0 && (
        <li className="pt-1 text-slate-600">Se hacen uno tras otro; te avisaremos al terminar.</li>
      )}
    </ul>
  )
}

/** Error al crear el stack: qué pasó, folio para soporte y consulta automática del reintento. */
function ErrorDeAprovisionamiento({ id, status }: { id: string; status: EstadoEmpresa }) {
  const [copiado, setCopiado] = useState(false)

  function copiarFolio() {
    void navigator.clipboard?.writeText(id).then(
      () => setCopiado(true),
      () => setCopiado(false),
    )
  }

  return (
    <div role="alert" className="space-y-3 rounded-lg border border-red-200 bg-red-50 p-4">
      <p className="text-sm font-medium text-red-700">{status.message ?? MESSAGES.error}</p>
      <p className="text-sm text-red-700">
        Si necesitas ayuda, contacta a soporte y comparte tu folio. Cuando Plataforma reintente,
        esta página mostrará el avance sin que la recargues.
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <span className="rounded-md border border-red-200 bg-white px-2 py-1 font-mono text-xs text-slate-700">
          Folio: {id}
        </span>
        <Button variant="outline" size="sm" onClick={copiarFolio}>
          <Copy size={16} aria-hidden="true" />
          {copiado ? 'Folio copiado' : 'Copiar folio'}
        </Button>
      </div>
    </div>
  )
}

/**
 * Empresa activa: con el plan B (sin SMTP) redirige sola al enlace de activación del subdominio;
 * en operación normal el enlace llega por correo y aquí se ofrece entrar al help desk.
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
    <div className="space-y-3 rounded-lg border border-emerald-200 bg-emerald-50 p-4">
      <p className="text-sm text-emerald-800">
        Tu help desk vive en <strong>{new URL(helpDesk).host}</strong>. Primero activa tu cuenta con
        el enlace del correo; después entra con tu correo y tu contraseña.
      </p>
      <a href={helpDesk} className={ctaClass}>
        Entrar a mi help desk
      </a>
      <p className="text-xs text-slate-600">¿No llegó el correo? Revisa tu carpeta de spam.</p>
    </div>
  )
}
