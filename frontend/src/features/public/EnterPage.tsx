import { useState } from 'react'
import type { FormEvent } from 'react'
import { ApiError, mensajeDeError } from '@/api/client'
import { SUBDOMINIO_REGEX, lookupCompany } from '@/api/public'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader } from '@/components/ui/card'
import { Field, Input } from '@/components/ui/form'
import { getRuntimeConfig, isTenantUrl, tenantUrl } from '@/config/runtime'
import { navegador } from '@/lib/routing'
import { slugify } from './subdomain'

/** /entrar: lleva al Service Desk de la empresa a partir del correo o del subdominio. */
export default function EnterPage() {
  const [correo, setCorreo] = useState('')
  const [subdominio, setSubdominio] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [errorSubdominio, setErrorSubdominio] = useState<string | undefined>()

  async function byEmail(event: FormEvent) {
    event.preventDefault()
    setError(null)
    setBusy(true)
    try {
      const r = await lookupCompany(correo.trim())
      // Solo se redirige al propio dominio; si la URL no lo es, se arma con el subdominio.
      navegador.abrir(isTenantUrl(r.url) ? r.url : tenantUrl(r.subdomain))
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 404
          ? 'No encontramos una empresa para ese correo. Prueba con el subdominio de tu empresa.'
          : mensajeDeError(e, 'No se pudo buscar tu empresa. Inténtalo de nuevo.'),
      )
      setBusy(false)
    }
  }

  function bySubdomain(event: FormEvent) {
    event.preventDefault()
    const sub = slugify(subdominio.trim())
    if (!SUBDOMINIO_REGEX.test(sub)) {
      setErrorSubdominio('Usa 3 a 30 caracteres: minúsculas, números y guiones.')
      return
    }
    navegador.abrir(tenantUrl(sub))
  }

  return (
    <div className="mx-auto max-w-xl space-y-6">
      <h1 className="text-xl font-bold text-slate-900">Entrar a mi empresa</h1>
      <Card>
        <CardHeader>
          <h2 className="font-semibold leading-none tracking-tight text-slate-900">
            Con tu correo
          </h2>
          <CardDescription>Buscamos la empresa de tu correo corporativo.</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={byEmail} className="space-y-3">
            <Field label="Correo" htmlFor="correo">
              <Input
                id="correo"
                type="email"
                required
                autoComplete="email"
                value={correo}
                onChange={(e) => setCorreo(e.target.value)}
              />
            </Field>
            <Button type="submit" variant="primary" disabled={busy} className="w-full sm:w-auto">
              {busy ? 'Buscando…' : 'Buscar mi empresa'}
            </Button>
          </form>
          {error && (
            <p
              role="alert"
              className="mt-3 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700"
            >
              {error}
            </p>
          )}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <h2 className="font-semibold leading-none tracking-tight text-slate-900">
            Con el subdominio
          </h2>
          <CardDescription>
            Si usas un correo personal (gmail, outlook…), escribe el subdominio de tu empresa.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={bySubdomain} className="space-y-3" noValidate>
            <Field
              label={`Subdominio (…${`.${getRuntimeConfig().baseDomain}`})`}
              htmlFor="sub"
              error={errorSubdominio}
            >
              <Input
                id="sub"
                autoComplete="off"
                spellCheck={false}
                invalid={Boolean(errorSubdominio)}
                aria-describedby={errorSubdominio ? 'sub-description' : undefined}
                value={subdominio}
                onChange={(e) => {
                  setSubdominio(e.target.value)
                  setErrorSubdominio(undefined)
                }}
              />
            </Field>
            <Button type="submit" variant="secondary" className="w-full sm:w-auto">
              Ir a mi empresa
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  )
}
