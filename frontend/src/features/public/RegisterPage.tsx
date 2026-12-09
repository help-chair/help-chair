import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ApiError, mensajeDeError } from '@/api/client'
import { registerCompany, type Tamano } from '@/api/public'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader } from '@/components/ui/card'
import { Field, Input, Select } from '@/components/ui/form'
import { getRuntimeConfig } from '@/config/runtime'
import { navigate, queryParam } from '@/lib/routing'
import { cn } from '@/lib/utils'
import { AVAILABILITY_TEXT, BLOCKING, slugify, useSubdomainAvailability } from './subdomain'
import { saveTrackingToken } from './tracking'

const TAMANOS: Tamano[] = ['1-10', '11-50', '51-200', '201-1000', '1000+']

const CORREO_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

type Campo =
  'nombre' | 'subdominio' | 'sector' | 'tamano' | 'pais' | 'adminNombre' | 'correo' | 'terminos'
type Errores = Partial<Record<Campo, string>>

/** Campos del contrato (`fields` del 422) → campos del formulario. */
const CAMPO_DEL_CONTRATO: Record<string, Campo> = {
  'company.name': 'nombre',
  'company.subdomain': 'subdominio',
  'company.sector': 'sector',
  'company.size': 'tamano',
  'company.country': 'pais',
  'admin.name': 'adminNombre',
  'admin.email': 'correo',
  accepts_terms: 'terminos',
  name: 'nombre',
  subdomain: 'subdominio',
  sector: 'sector',
  size: 'tamano',
  country: 'pais',
  email: 'correo',
}

function erroresDelServicio(fields?: Record<string, string>): Errores {
  const errores: Errores = {}
  for (const [clave, mensaje] of Object.entries(fields ?? {})) {
    const campo = CAMPO_DEL_CONTRATO[clave]
    if (campo) errores[campo] = mensaje
  }
  return errores
}

const describedBy = (id: string, mensaje?: string) => (mensaje ? `${id}-description` : undefined)

/** /registro: alta de la empresa con los datos mínimos (contracts/gateway, `POST /companies`). */
export default function RegisterPage() {
  const [nombre, setNombre] = useState('')
  // La landing puede enviar el subdominio elegido: /registro?subdominio=acme
  const [subdominio, setSubdominio] = useState(() => slugify(queryParam('subdominio') ?? ''))
  const [sector, setSector] = useState('')
  const [tamano, setTamano] = useState<Tamano | ''>('')
  const [pais, setPais] = useState('')
  const [adminNombre, setAdminNombre] = useState('')
  const [correo, setCorreo] = useState('')
  const [acepta, setAcepta] = useState(false)
  const [availability, setAvailability] = useSubdomainAvailability(subdominio)
  const [errores, setErrores] = useState<Errores>({})
  const [intentos, setIntentos] = useState(0)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const formRef = useRef<HTMLFormElement>(null)

  const baseDomain = getRuntimeConfig().baseDomain
  const subdominioBloqueado = BLOCKING.includes(availability)

  // Tras un envío con errores, lleva el foco al primer campo inválido.
  useEffect(() => {
    if (intentos > 0) formRef.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus()
  }, [intentos])

  function validar(): Errores {
    const found: Errores = {}
    if (!nombre.trim()) found.nombre = 'Escribe el nombre de la empresa.'
    if (!subdominio || availability === 'invalido') found.subdominio = AVAILABILITY_TEXT.invalido
    else if (subdominioBloqueado) found.subdominio = AVAILABILITY_TEXT[availability]
    if (pais.trim() && !/^[a-zA-Z]{2}$/.test(pais.trim())) {
      found.pais = 'Usa el código de 2 letras (p. ej. MX).'
    }
    if (!adminNombre.trim()) found.adminNombre = 'Escribe tu nombre.'
    if (!CORREO_REGEX.test(correo.trim())) found.correo = 'Escribe un correo válido.'
    if (!acepta) found.terminos = 'Acepta los términos de uso para continuar.'
    return found
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    const found = validar()
    setErrores(found)
    if (Object.keys(found).length > 0) {
      setIntentos((n) => n + 1)
      return
    }
    setSubmitting(true)
    try {
      const created = await registerCompany({
        company: {
          name: nombre.trim(),
          subdomain: subdominio,
          ...(sector.trim() && { sector: sector.trim() }),
          ...(tamano && { size: tamano }),
          ...(pais.trim() && { country: pais.trim().toUpperCase() }),
        },
        admin: { name: adminNombre.trim(), email: correo.trim() },
        accepts_terms: true,
      })
      saveTrackingToken(created.id, created.tracking_token)
      navigate(`/estado/${created.id}`)
    } catch (e) {
      setSubmitting(false)
      if (e instanceof ApiError && e.status === 409) {
        setAvailability('ocupado')
        setErrores({ subdominio: AVAILABILITY_TEXT.ocupado })
        setIntentos((n) => n + 1)
        return
      }
      if (e instanceof ApiError && e.status === 422) {
        const porCampo = erroresDelServicio(e.fields)
        if (Object.keys(porCampo).length > 0) {
          setErrores(porCampo)
          setIntentos((n) => n + 1)
        }
      }
      setError(
        e instanceof ApiError && e.status === 429 && e.retryAfter
          ? `Demasiados intentos. Espera ${Math.ceil(e.retryAfter / 60)} min e inténtalo de nuevo.`
          : mensajeDeError(e, 'No se pudo enviar el registro. Inténtalo de nuevo.'),
      )
    }
  }

  return (
    <div className="mx-auto max-w-xl">
      <Card>
        <CardHeader>
          <h1 className="text-xl font-bold leading-none tracking-tight text-slate-900">
            Registrar mi empresa
          </h1>
          <CardDescription>
            Solo pedimos lo mínimo. Servicios, SLA y usuarios los configurarás después, dentro de tu
            help desk.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form ref={formRef} onSubmit={onSubmit} className="space-y-4" noValidate>
            <Field label="Nombre de la empresa" htmlFor="nombre" required error={errores.nombre}>
              <Input
                id="nombre"
                maxLength={120}
                autoComplete="organization"
                invalid={Boolean(errores.nombre)}
                aria-describedby={describedBy('nombre', errores.nombre)}
                value={nombre}
                onChange={(e) => setNombre(e.target.value)}
              />
            </Field>

            <div className="space-y-1.5">
              <label htmlFor="subdominio" className="block text-sm font-medium text-slate-700">
                Subdominio
                <span className="text-red-600" aria-hidden="true">
                  {' '}
                  *
                </span>
              </label>
              <div className="flex items-center gap-2">
                <Input
                  id="subdominio"
                  minLength={3}
                  maxLength={30}
                  autoComplete="off"
                  spellCheck={false}
                  invalid={Boolean(errores.subdominio) || subdominioBloqueado}
                  aria-describedby="subdominio-estado"
                  className="min-w-0 flex-1"
                  value={subdominio}
                  onChange={(e) => {
                    setSubdominio(slugify(e.target.value))
                    setErrores((actual) => ({ ...actual, subdominio: undefined }))
                  }}
                />
                <span
                  title={`.${baseDomain}`}
                  className="max-w-[50%] truncate text-sm text-slate-600 sm:max-w-none"
                >
                  .{baseDomain}
                </span>
              </div>
              <p
                id="subdominio-estado"
                role="status"
                aria-live="polite"
                className={cn(
                  'text-xs',
                  availability === 'ok' && 'text-emerald-700',
                  availability === 'checking' && 'text-slate-600',
                  (subdominioBloqueado || availability === 'error' || errores.subdominio) &&
                    'font-medium text-red-700',
                )}
              >
                {errores.subdominio ?? AVAILABILITY_TEXT[availability]}
              </p>
            </div>

            <div className="grid gap-4 sm:grid-cols-3">
              <Field label="Sector (opcional)" htmlFor="sector" error={errores.sector}>
                <Input
                  id="sector"
                  maxLength={60}
                  invalid={Boolean(errores.sector)}
                  aria-describedby={describedBy('sector', errores.sector)}
                  value={sector}
                  onChange={(e) => setSector(e.target.value)}
                />
              </Field>
              <Field label="Empleados (opcional)" htmlFor="tamano" error={errores.tamano}>
                <Select
                  id="tamano"
                  invalid={Boolean(errores.tamano)}
                  aria-describedby={describedBy('tamano', errores.tamano)}
                  value={tamano}
                  onChange={(e) => setTamano(e.target.value as Tamano | '')}
                >
                  <option value="">—</option>
                  {TAMANOS.map((t) => (
                    <option key={t} value={t}>
                      {t}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="País (opcional)" htmlFor="pais" error={errores.pais}>
                <Input
                  id="pais"
                  maxLength={2}
                  placeholder="MX"
                  autoComplete="country"
                  invalid={Boolean(errores.pais)}
                  aria-describedby={describedBy('pais', errores.pais)}
                  value={pais}
                  onChange={(e) => setPais(e.target.value)}
                />
              </Field>
            </div>

            <Field
              label="Tu nombre (administrador)"
              htmlFor="admin-nombre"
              required
              error={errores.adminNombre}
            >
              <Input
                id="admin-nombre"
                maxLength={120}
                autoComplete="name"
                invalid={Boolean(errores.adminNombre)}
                aria-describedby={describedBy('admin-nombre', errores.adminNombre)}
                value={adminNombre}
                onChange={(e) => setAdminNombre(e.target.value)}
              />
            </Field>
            <Field
              label="Tu correo"
              htmlFor="correo"
              required
              hint="Te enviaremos un enlace para verificarlo. Caduca en 24 horas."
              error={errores.correo}
            >
              <Input
                id="correo"
                type="email"
                autoComplete="email"
                invalid={Boolean(errores.correo)}
                aria-describedby="correo-description"
                value={correo}
                onChange={(e) => setCorreo(e.target.value)}
              />
            </Field>

            <div className="space-y-1">
              <label className="flex items-start gap-2 text-sm text-slate-700" htmlFor="terminos">
                <input
                  id="terminos"
                  type="checkbox"
                  className="mt-1"
                  aria-invalid={Boolean(errores.terminos) || undefined}
                  aria-describedby={describedBy('terminos', errores.terminos)}
                  checked={acepta}
                  onChange={(e) => {
                    setAcepta(e.target.checked)
                    setErrores((actual) => ({ ...actual, terminos: undefined }))
                  }}
                />
                Acepto los términos de uso.
              </label>
              {errores.terminos && (
                <p id="terminos-description" className="text-xs font-medium text-red-700">
                  {errores.terminos}
                </p>
              )}
            </div>

            {error && (
              <p
                role="alert"
                className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700"
              >
                {error}
              </p>
            )}

            <Button type="submit" variant="primary" disabled={submitting}>
              {submitting ? 'Enviando…' : 'Crear mi help desk'}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  )
}
