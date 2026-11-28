import { useEffect, useRef, useState } from 'react'
import { CheckCircle2, Loader2, MailWarning } from 'lucide-react'
import { ApiError, mensajeDeError } from '@/api/client'
import { verifyCompany } from '@/api/public'
import { Link } from '@/components/Link'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { getRuntimeConfig } from '@/config/runtime'
import { clearQuery, navigate, queryParam } from '@/lib/routing'
import { ctaClass } from './PublicLayout'
import { getTrackingToken } from './tracking'

type State =
  { kind: 'loading' } | { kind: 'ok'; subdomain: string } | { kind: 'error'; text: string }

function mensaje(error: unknown): string {
  if (error instanceof ApiError && error.status === 400) {
    return 'El enlace no es válido, ya se usó o expiró (dura 24 horas). Vuelve a registrar tu empresa.'
  }
  if (error instanceof ApiError && error.status === 429) {
    return 'Demasiados intentos. Espera unos minutos y vuelve a abrir el enlace del correo.'
  }
  return mensajeDeError(error, 'No se pudo verificar el correo. Inténtalo más tarde.')
}

/**
 * /verificar?token=…: confirma el correo del administrador (`POST /companies/verify`).
 * El token es de un solo uso: se lee una vez, se quita de la URL y nunca se reenvía.
 */
export default function VerifyPage() {
  const [state, setState] = useState<State>({ kind: 'loading' })
  const started = useRef(false)

  useEffect(() => {
    // StrictMode ejecuta los efectos dos veces en desarrollo: el token solo se envía una vez.
    if (started.current) return
    started.current = true
    const token = queryParam('token')
    clearQuery()
    if (!token) {
      setState({
        kind: 'error',
        text: 'El enlace de verificación está incompleto. Ábrelo tal como llegó a tu correo.',
      })
      return
    }
    verifyCompany(token).then(
      (r) => {
        // Si este navegador hizo el registro, pasa directo a la pantalla de progreso.
        if (getTrackingToken(r.id)) navigate(`/estado/${r.id}`, { replace: true })
        else setState({ kind: 'ok', subdomain: r.subdomain })
      },
      (e: unknown) => setState({ kind: 'error', text: mensaje(e) }),
    )
  }, [])

  return (
    <div className="mx-auto max-w-xl">
      <Card>
        <CardHeader>
          <CardTitle>
            <h1 className="text-xl font-bold text-slate-900">Verificación de correo</h1>
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div role="status" aria-live="polite" className="space-y-4">
            {state.kind === 'loading' && (
              <p className="flex items-center gap-2 text-sm text-slate-600">
                <Loader2 size={16} aria-hidden="true" className="animate-spin" />
                Verificando tu correo…
              </p>
            )}
            {state.kind === 'ok' && (
              <div className="flex items-start gap-3 rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-800">
                <CheckCircle2 size={20} aria-hidden="true" className="mt-0.5 shrink-0" />
                <p>
                  ¡Correo verificado! Estamos creando tu help desk en{' '}
                  <strong>
                    {state.subdomain}.{getRuntimeConfig().baseDomain}
                  </strong>
                  . Te enviaremos otro correo con el enlace para activar tu cuenta.
                </p>
              </div>
            )}
          </div>
          {state.kind === 'error' && (
            <div className="space-y-4">
              <div
                role="alert"
                className="flex items-start gap-3 rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700"
              >
                <MailWarning size={20} aria-hidden="true" className="mt-0.5 shrink-0" />
                <p>{state.text}</p>
              </div>
              <Link to="/registro" className={ctaClass}>
                Volver al registro
              </Link>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
