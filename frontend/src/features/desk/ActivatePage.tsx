import { useEffect, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { CheckCircle2, Circle, Eye, EyeOff, KeyRound } from 'lucide-react'
import { activateAccount } from '@/api/access'
import { ApiError, mensajeDeError } from '@/api/client'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Field, Input } from '@/components/ui/form'
import { clearQuery, navigate, queryParam } from '@/lib/routing'
import { cn } from '@/lib/utils'

/** Política de contraseñas del contrato de Accesos (`Password`: 12 a 128 caracteres). */
export const MIN_LENGTH = 12
export const MAX_LENGTH = 128
/** Segundos antes de llevar al inicio de sesión tras activar. */
export const LOGIN_REDIRECT_SECONDS = 5

/**
 * /activar#token=… en el subdominio de la empresa: el administrador (o un usuario invitado)
 * define su contraseña (`POST /api/access/v1/activate`). El token es de un solo uso: se lee una
 * vez y se quita de la URL para que no quede en el historial.
 */
export default function ActivatePage() {
  const [token] = useState(
    () => new URLSearchParams(window.location.hash.slice(1)).get('token') ?? queryParam('token'),
  )
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [ver, setVer] = useState(false)
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [errorPassword, setErrorPassword] = useState<string | undefined>()
  const [segundos, setSegundos] = useState(LOGIN_REDIRECT_SECONDS)

  useEffect(() => {
    clearQuery()
  }, [])

  // Al activar, cuenta hacia atrás y lleva al inicio de sesión del mismo subdominio.
  useEffect(() => {
    if (!done) return
    if (segundos === 0) {
      navigate('/', { replace: true })
      return
    }
    const timer = window.setTimeout(() => setSegundos((s) => s - 1), 1000)
    return () => window.clearTimeout(timer)
  }, [done, segundos])

  const largoOk = password.length >= MIN_LENGTH && password.length <= MAX_LENGTH
  const coinciden = password.length > 0 && password === confirm

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    setErrorPassword(undefined)
    if (!largoOk) {
      setErrorPassword(`Usa de ${MIN_LENGTH} a ${MAX_LENGTH} caracteres.`)
      return
    }
    if (!coinciden) return setError('Las contraseñas no coinciden.')
    setBusy(true)
    try {
      await activateAccount(token ?? '', password)
      setPassword('')
      setConfirm('')
      setDone(true)
    } catch (e) {
      setBusy(false)
      if (e instanceof ApiError && e.fields?.password) {
        setErrorPassword(e.fields.password)
        return
      }
      setError(
        e instanceof ApiError && e.status === 400
          ? `${e.message || 'El enlace no es válido, ya se usó o expiró.'} Pide un enlace nuevo a quien te invitó o a soporte.`
          : mensajeDeError(e, 'No se pudo activar la cuenta. Inténtalo de nuevo.'),
      )
    }
  }

  return (
    <main className="mx-auto max-w-md px-4 py-16">
      <Card>
        <CardHeader>
          <CardTitle>
            <h1 className="flex items-center gap-2 text-xl font-bold text-slate-900">
              <KeyRound size={20} aria-hidden="true" className="text-primary" />
              Activa tu cuenta
            </h1>
          </CardTitle>
          <CardDescription>
            Define tu contraseña para entrar al help desk de{' '}
            <strong className="text-slate-700">{window.location.host}</strong>.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {!token ? (
            <p role="alert" className="text-sm text-red-700">
              El enlace de activación está incompleto. Ábrelo tal como llegó a tu correo.
            </p>
          ) : done ? (
            <div className="space-y-4" role="status">
              <p className="flex items-start gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-800">
                <CheckCircle2 size={20} aria-hidden="true" className="mt-0.5 shrink-0" />
                ¡Listo! Tu cuenta quedó activa. Te llevamos al inicio de sesión en {segundos} s.
              </p>
              <Button variant="primary" onClick={() => navigate('/', { replace: true })}>
                Iniciar sesión
              </Button>
            </div>
          ) : (
            <form onSubmit={onSubmit} className="space-y-4" noValidate>
              <Field label="Contraseña" htmlFor="password" required error={errorPassword}>
                <div className="relative">
                  <Input
                    id="password"
                    type={ver ? 'text' : 'password'}
                    autoComplete="new-password"
                    maxLength={MAX_LENGTH}
                    className="pr-11"
                    invalid={Boolean(errorPassword)}
                    aria-describedby="password-reglas"
                    value={password}
                    onChange={(e) => {
                      setPassword(e.target.value)
                      setErrorPassword(undefined)
                    }}
                  />
                  <button
                    type="button"
                    aria-label={ver ? 'Ocultar contraseña' : 'Mostrar contraseña'}
                    onClick={() => setVer((v) => !v)}
                    className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1.5 text-slate-500 hover:text-slate-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    {ver ? (
                      <EyeOff size={16} aria-hidden="true" />
                    ) : (
                      <Eye size={16} aria-hidden="true" />
                    )}
                  </button>
                </div>
              </Field>
              <Field label="Repite la contraseña" htmlFor="confirm" required>
                <Input
                  id="confirm"
                  type={ver ? 'text' : 'password'}
                  autoComplete="new-password"
                  maxLength={MAX_LENGTH}
                  aria-describedby="password-reglas"
                  value={confirm}
                  onChange={(e) => setConfirm(e.target.value)}
                />
              </Field>

              <ul id="password-reglas" className="space-y-1 text-xs" aria-label="Requisitos">
                <Regla cumple={largoOk}>
                  De {MIN_LENGTH} a {MAX_LENGTH} caracteres
                </Regla>
                <Regla cumple={coinciden}>Las dos contraseñas coinciden</Regla>
              </ul>

              {error && (
                <p
                  role="alert"
                  className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700"
                >
                  {error}
                </p>
              )}
              <Button type="submit" variant="primary" disabled={busy}>
                {busy ? 'Activando…' : 'Activar cuenta'}
              </Button>
            </form>
          )}
        </CardContent>
      </Card>
    </main>
  )
}

function Regla({ cumple, children }: { cumple: boolean; children: ReactNode }) {
  const Icono = cumple ? CheckCircle2 : Circle
  return (
    <li className={cn('flex items-center gap-1.5', cumple ? 'text-emerald-700' : 'text-slate-500')}>
      <Icono size={14} aria-hidden="true" />
      {children}
      <span className="sr-only">{cumple ? ' (cumplido)' : ' (pendiente)'}</span>
    </li>
  )
}
