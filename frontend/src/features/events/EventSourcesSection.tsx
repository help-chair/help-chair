import { useCallback, useEffect, useId, useState } from 'react'
import { Check, Copy, KeyRound, Pencil, Plus, RefreshCw, Trash2, Webhook, X } from 'lucide-react'
import { ApiError, mensajeDeError } from '@/api/client'
import {
  actualizarFuenteEvento,
  crearFuenteEvento,
  eliminarFuenteEvento,
  listarFuentesEventos,
  rotarClaveFuenteEvento,
} from '@/api/events'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Field, Input, Select } from '@/components/ui/form'
import { Modal } from '@/components/ui/modal'
import { TIPO_FUENTE_LABEL } from './data'
import type { EventSource, EventSourceKind } from './types'
import { useEsEscritorio } from './useEsEscritorio'

const TIPOS_FUENTE: EventSourceKind[] = ['WEBHOOK', 'SERVICE', 'USER_FORM', 'INTERNAL']

const USA_CLAVE_API = new Set<EventSourceKind>(['WEBHOOK', 'SERVICE'])

interface SourceForm {
  name: string
  kind: EventSourceKind
  is_active: boolean
}

const FORM_INICIAL: SourceForm = {
  name: '',
  kind: 'WEBHOOK',
  is_active: true,
}

export function EventSourcesSection() {
  const [fuentes, setFuentes] = useState<EventSource[]>([])
  const [cargando, setCargando] = useState(true)
  const [errorCarga, setErrorCarga] = useState('')
  const [errorAccion, setErrorAccion] = useState('')

  // Clave de API recién emitida (solo en memoria, visible una sola vez).
  const [claveEmitida, setClaveEmitida] = useState<{ nombre: string; clave: string } | null>(null)
  const [copiada, setCopiada] = useState(false)
  const [rotandoId, setRotandoId] = useState<number | null>(null)

  const [modalAbierto, setModalAbierto] = useState(false)
  const [editando, setEditando] = useState<EventSource | null>(null)
  const [form, setForm] = useState<SourceForm>(FORM_INICIAL)
  const [errorForm, setErrorForm] = useState('')
  const [erroresCampo, setErroresCampo] = useState<Record<string, string>>({})
  const [guardando, setGuardando] = useState(false)

  const esEscritorio = useEsEscritorio()
  const nombreId = useId()
  const tipoId = useId()
  const activaId = useId()

  const cargar = useCallback(() => {
    setCargando(true)
    setErrorCarga('')
    listarFuentesEventos().then(
      (lista) => {
        setFuentes(Array.isArray(lista) ? lista : [])
        setCargando(false)
      },
      (err: unknown) => {
        setErrorCarga(mensajeDeError(err, 'No se pudieron cargar las fuentes de eventos.'))
        setCargando(false)
      },
    )
  }, [])

  useEffect(() => {
    cargar()
  }, [cargar])

  function abrirCrear() {
    setEditando(null)
    setForm(FORM_INICIAL)
    setErrorForm('')
    setErroresCampo({})
    setModalAbierto(true)
  }

  function abrirEditar(fuente: EventSource) {
    setEditando(fuente)
    setForm({
      name: fuente.name,
      kind: fuente.kind,
      is_active: fuente.is_active,
    })
    setErrorForm('')
    setErroresCampo({})
    setModalAbierto(true)
  }

  async function guardar(e: React.FormEvent) {
    e.preventDefault()
    setErrorForm('')
    setErroresCampo({})

    const nombreLimpio = form.name.trim()
    if (!nombreLimpio) {
      setErroresCampo({ name: 'Escribe un nombre para la fuente.' })
      return
    }

    setGuardando(true)
    try {
      if (editando) {
        const actualizada = await actualizarFuenteEvento(editando.id, {
          name: nombreLimpio,
          is_active: form.is_active,
        })
        setFuentes((prev) =>
          prev
            .map((f) => (f.id === actualizada.id ? actualizada : f))
            .sort((a, b) => a.name.localeCompare(b.name)),
        )
      } else {
        const creada = await crearFuenteEvento({
          name: nombreLimpio,
          kind: form.kind,
          is_active: form.is_active,
        })
        const { api_key, ...fuenteSinClave } = creada
        setFuentes((prev) => [...prev, fuenteSinClave].sort((a, b) => a.name.localeCompare(b.name)))
        if (api_key) {
          setClaveEmitida({ nombre: creada.name, clave: api_key })
          setCopiada(false)
        }
      }
      setModalAbierto(false)
    } catch (err: unknown) {
      if (err instanceof ApiError && err.fields) setErroresCampo(err.fields)
      setErrorForm(mensajeDeError(err, 'No se pudo guardar la fuente de eventos.'))
    } finally {
      setGuardando(false)
    }
  }

  async function rotarClave(fuente: EventSource) {
    setErrorAccion('')
    setRotandoId(fuente.id)
    try {
      const res = await rotarClaveFuenteEvento(fuente.id)
      if (res.api_key) {
        setClaveEmitida({ nombre: res.name, clave: res.api_key })
        setCopiada(false)
      }
    } catch (err: unknown) {
      setErrorAccion(mensajeDeError(err, 'No se pudo rotar la clave de API de la fuente.'))
    } finally {
      setRotandoId(null)
    }
  }

  async function eliminar(fuente: EventSource) {
    setErrorAccion('')
    try {
      await eliminarFuenteEvento(fuente.id)
      setFuentes((prev) => prev.filter((f) => f.id !== fuente.id))
    } catch (err: unknown) {
      setErrorAccion(
        mensajeDeError(
          err,
          'No se pudo eliminar la fuente. Si ya tiene eventos registrados, desactívala en su lugar.',
        ),
      )
    }
  }

  async function copiarClave() {
    if (!claveEmitida) return
    try {
      await navigator.clipboard.writeText(claveEmitida.clave)
      setCopiada(true)
    } catch {
      setCopiada(false)
    }
  }

  return (
    <Card>
      <CardHeader className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div className="flex items-start gap-3">
          <span className="p-2 bg-indigo-50 text-indigo-700 rounded-lg shrink-0" aria-hidden="true">
            <Webhook size={18} />
          </span>
          <div>
            <CardTitle>Fuentes de Eventos y Claves de API</CardTitle>
            <CardDescription className="text-slate-600">
              Registra sistemas externos (Webhook o Servicio) con clave <code>X-API-Key</code>{' '}
              propia, rota credenciales o desactiva fuentes al instante.
            </CardDescription>
          </div>
        </div>
        <Button size="sm" onClick={abrirCrear}>
          <Plus size={16} aria-hidden="true" />
          Nueva fuente
        </Button>
      </CardHeader>

      <CardContent className="space-y-4">
        {claveEmitida && (
          <div
            role="status"
            aria-live="polite"
            className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 space-y-2.5 text-xs text-emerald-900"
          >
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-center gap-2 font-semibold">
                <KeyRound size={15} aria-hidden="true" className="text-emerald-700" />
                <span>Clave de API generada para «{claveEmitida.nombre}»</span>
              </div>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                aria-label="Ocultar clave de API"
                onClick={() => setClaveEmitida(null)}
              >
                <X size={14} aria-hidden="true" />
              </Button>
            </div>
            <p className="text-emerald-800">
              Guarda esta clave ahora: <strong>no se volverá a mostrar</strong>. Envíala en la
              cabecera <code>X-API-Key</code> al registrar eventos.
            </p>
            <div className="flex flex-col sm:flex-row sm:items-center gap-2">
              <code className="flex-1 rounded-lg border border-emerald-200 bg-white px-3 py-2 font-mono text-xs text-slate-900 break-all">
                {claveEmitida.clave}
              </code>
              <Button type="button" size="sm" variant="outline" onClick={() => void copiarClave()}>
                {copiada ? (
                  <>
                    <Check size={14} aria-hidden="true" />
                    Clave copiada
                  </>
                ) : (
                  <>
                    <Copy size={14} aria-hidden="true" />
                    Copiar clave
                  </>
                )}
              </Button>
            </div>
          </div>
        )}

        {errorAccion && (
          <div
            role="alert"
            className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-700"
          >
            {errorAccion}
          </div>
        )}

        {cargando && (
          <p role="status" className="text-sm text-slate-600 py-4 text-center">
            Cargando fuentes de eventos…
          </p>
        )}

        {!cargando && errorCarga && (
          <div
            role="alert"
            className="rounded-lg border border-red-200 bg-red-50 p-4 text-xs text-red-700 space-y-2"
          >
            <p className="font-semibold">No se pudieron cargar las fuentes de eventos.</p>
            <p>{errorCarga}</p>
            <Button size="sm" variant="outline" onClick={cargar}>
              Reintentar
            </Button>
          </div>
        )}

        {!cargando && !errorCarga && fuentes.length === 0 && (
          <p className="text-sm text-slate-600 py-4 text-center">
            Aún no hay fuentes registradas. Crea una fuente Webhook o Servicio para obtener su clave
            de API.
          </p>
        )}

        {!cargando && !errorCarga && fuentes.length > 0 && esEscritorio && (
          <div className="overflow-x-auto border border-border rounded-lg">
            <table
              aria-label="Fuentes de eventos configuradas"
              className="w-full min-w-[640px] text-left text-sm"
            >
              <thead className="bg-slate-50 text-xs uppercase text-slate-600 border-b border-border">
                <tr>
                  <th scope="col" className="px-4 py-3">
                    Nombre
                  </th>
                  <th scope="col" className="px-4 py-3">
                    Tipo
                  </th>
                  <th scope="col" className="px-4 py-3">
                    Autenticación
                  </th>
                  <th scope="col" className="px-4 py-3">
                    Estado
                  </th>
                  <th scope="col" className="px-4 py-3 text-right">
                    Acciones
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {fuentes.map((f) => {
                  const soportaClave = USA_CLAVE_API.has(f.kind)
                  return (
                    <tr key={f.id}>
                      <td className="px-4 py-3 font-medium text-slate-800">{f.name}</td>
                      <td className="px-4 py-3">
                        <Badge variant="info">{TIPO_FUENTE_LABEL[f.kind]}</Badge>
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-600">
                        {soportaClave ? 'Clave X-API-Key' : 'Sin clave'}
                      </td>
                      <td className="px-4 py-3">
                        <Badge variant={f.is_active ? 'success' : 'default'}>
                          {f.is_active ? 'Activa' : 'Inactiva'}
                        </Badge>
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex items-center justify-end gap-1.5">
                          {soportaClave && (
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              disabled={rotandoId === f.id}
                              aria-label={`Rotar clave de ${f.name}`}
                              onClick={() => void rotarClave(f)}
                            >
                              <RefreshCw
                                size={14}
                                aria-hidden="true"
                                className={rotandoId === f.id ? 'animate-spin' : ''}
                              />
                              Rotar clave
                            </Button>
                          )}
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            aria-label={`Editar fuente ${f.name}`}
                            onClick={() => abrirEditar(f)}
                          >
                            <Pencil size={14} aria-hidden="true" />
                            Editar
                          </Button>
                          <Button
                            type="button"
                            size="sm"
                            variant="ghost"
                            aria-label={`Eliminar fuente ${f.name}`}
                            onClick={() => void eliminar(f)}
                          >
                            <Trash2 size={14} aria-hidden="true" />
                            Eliminar
                          </Button>
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}

        {!cargando && !errorCarga && fuentes.length > 0 && !esEscritorio && (
          <ul aria-label="Fuentes de eventos configuradas" className="space-y-3">
            {fuentes.map((f) => {
              const soportaClave = USA_CLAVE_API.has(f.kind)
              return (
                <li
                  key={f.id}
                  className="rounded-xl border border-border bg-white p-4 space-y-2.5 text-sm"
                >
                  <div className="flex items-start justify-between gap-2">
                    <p className="font-semibold text-slate-900">{f.name}</p>
                    <Badge variant={f.is_active ? 'success' : 'default'}>
                      {f.is_active ? 'Activa' : 'Inactiva'}
                    </Badge>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
                    <Badge variant="info">{TIPO_FUENTE_LABEL[f.kind]}</Badge>
                    <span>{soportaClave ? 'Clave X-API-Key' : 'Sin clave'}</span>
                  </div>
                  <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
                    {soportaClave && (
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={rotandoId === f.id}
                        aria-label={`Rotar clave de ${f.name}`}
                        onClick={() => void rotarClave(f)}
                      >
                        <RefreshCw
                          size={14}
                          aria-hidden="true"
                          className={rotandoId === f.id ? 'animate-spin' : ''}
                        />
                        Rotar clave
                      </Button>
                    )}
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      aria-label={`Editar fuente ${f.name}`}
                      onClick={() => abrirEditar(f)}
                    >
                      <Pencil size={14} aria-hidden="true" />
                      Editar
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      aria-label={`Eliminar fuente ${f.name}`}
                      onClick={() => void eliminar(f)}
                    >
                      <Trash2 size={14} aria-hidden="true" />
                      Eliminar
                    </Button>
                  </div>
                </li>
              )
            })}
          </ul>
        )}
      </CardContent>

      <Modal
        open={modalAbierto}
        onClose={() => setModalAbierto(false)}
        title={editando ? `Editar fuente: ${editando.name}` : 'Nueva fuente de eventos'}
        description="Las fuentes Webhook y Servicio generan una clave X-API-Key única al crearse."
      >
        <form onSubmit={(e) => void guardar(e)} className="flex min-h-0 flex-1 flex-col">
          <div className="space-y-4 overflow-y-auto p-5 sm:p-6">
            {errorForm && (
              <div
                role="alert"
                className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-700"
              >
                {errorForm}
              </div>
            )}

            <Field
              label="Nombre de la fuente"
              htmlFor={nombreId}
              required
              hint="Máximo 100 caracteres. Debe ser único en la empresa."
              error={erroresCampo.name}
            >
              <Input
                id={nombreId}
                maxLength={100}
                value={form.name}
                invalid={Boolean(erroresCampo.name)}
                aria-describedby={`${nombreId}-description`}
                placeholder="Ej. Prometheus Alertmanager"
                onChange={(e) => setForm((prev) => ({ ...prev, name: e.target.value }))}
              />
            </Field>

            <Field
              label="Tipo de fuente"
              htmlFor={tipoId}
              required={!editando}
              hint={
                editando
                  ? 'El tipo de fuente no se puede cambiar al editar.'
                  : 'Webhook y Servicio reciben clave X-API-Key; Formulario e Interno no.'
              }
              error={erroresCampo.kind}
            >
              <Select
                id={tipoId}
                value={form.kind}
                disabled={Boolean(editando)}
                onChange={(e) =>
                  setForm((prev) => ({ ...prev, kind: e.target.value as EventSourceKind }))
                }
              >
                {TIPOS_FUENTE.map((t) => (
                  <option key={t} value={t}>
                    {TIPO_FUENTE_LABEL[t]}
                  </option>
                ))}
              </Select>
            </Field>

            <div className="flex items-center gap-2">
              <input
                id={activaId}
                type="checkbox"
                checked={form.is_active}
                onChange={(e) => setForm((prev) => ({ ...prev, is_active: e.target.checked }))}
                className="h-4 w-4 rounded border-border text-primary focus-visible:ring-2 focus-visible:ring-ring"
              />
              <label htmlFor={activaId} className="text-sm text-slate-700">
                Fuente activa (desactivarla bloquea inmediatamente su clave de API)
              </label>
            </div>
          </div>

          <div className="flex flex-col-reverse gap-3 border-t border-border/50 p-5 sm:flex-row sm:justify-end">
            <Button type="button" variant="outline" onClick={() => setModalAbierto(false)}>
              Cancelar
            </Button>
            <Button type="submit" disabled={guardando}>
              {guardando ? 'Guardando…' : editando ? 'Guardar Cambios' : 'Crear Fuente'}
            </Button>
          </div>
        </form>
      </Modal>
    </Card>
  )
}
