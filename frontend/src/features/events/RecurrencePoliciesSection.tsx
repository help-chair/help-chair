import { useCallback, useEffect, useId, useState } from 'react'
import { Pencil, Plus, Repeat, Trash2 } from 'lucide-react'
import { ApiError, mensajeDeError } from '@/api/client'
import {
  actualizarPoliticaRecurrencia,
  crearPoliticaRecurrencia,
  eliminarPoliticaRecurrencia,
  listarPoliticasRecurrencia,
} from '@/api/events'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Field, Input, Select } from '@/components/ui/form'
import { Modal } from '@/components/ui/modal'
import { ACCION_RECURRENCIA_LABEL, CATEGORIA_LABEL, TIPO_LABEL } from './data'
import type {
  BusinessService,
  EventCategory,
  EventType,
  RecurrenceAction,
  RecurrencePolicy,
} from './types'
import { useEsEscritorio } from './useEsEscritorio'

const TIPOS: EventType[] = ['INFORMATION', 'WARNING', 'EXCEPTION']
const CATEGORIAS = Object.keys(CATEGORIA_LABEL) as EventCategory[]
const ACCIONES: RecurrenceAction[] = ['WATCH_ALERT', 'CREATE_PROBLEM']

interface RecurrenceForm {
  event_type: EventType | ''
  category: EventCategory | ''
  service_code: string
  threshold_count: string
  window_days: string
  action: RecurrenceAction
  is_active: boolean
}

const FORM_INICIAL: RecurrenceForm = {
  event_type: 'WARNING',
  category: '',
  service_code: '',
  threshold_count: '3',
  window_days: '7',
  action: 'WATCH_ALERT',
  is_active: true,
}

interface RecurrencePoliciesSectionProps {
  servicios: BusinessService[]
}

export function RecurrencePoliciesSection({ servicios }: RecurrencePoliciesSectionProps) {
  const [politicas, setPoliticas] = useState<RecurrencePolicy[]>([])
  const [cargando, setCargando] = useState(true)
  const [errorCarga, setErrorCarga] = useState('')
  const [errorAccion, setErrorAccion] = useState('')

  const [modalAbierto, setModalAbierto] = useState(false)
  const [editando, setEditando] = useState<RecurrencePolicy | null>(null)
  const [form, setForm] = useState<RecurrenceForm>(FORM_INICIAL)
  const [errorForm, setErrorForm] = useState('')
  const [erroresCampo, setErroresCampo] = useState<Record<string, string>>({})
  const [guardando, setGuardando] = useState(false)

  const esEscritorio = useEsEscritorio()
  const tipoId = useId()
  const categoriaId = useId()
  const servicioId = useId()
  const umbralId = useId()
  const ventanaId = useId()
  const accionId = useId()
  const activaId = useId()

  const cargar = useCallback(() => {
    setCargando(true)
    setErrorCarga('')
    listarPoliticasRecurrencia().then(
      (lista) => {
        setPoliticas(Array.isArray(lista) ? lista : [])
        setCargando(false)
      },
      (err: unknown) => {
        setErrorCarga(mensajeDeError(err, 'No se pudieron cargar las políticas de recurrencia.'))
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

  function abrirEditar(politica: RecurrencePolicy) {
    setEditando(politica)
    setForm({
      event_type: politica.event_type ?? '',
      category: politica.category ?? '',
      service_code: politica.service_code ?? '',
      threshold_count: String(politica.threshold_count),
      window_days: String(politica.window_days),
      action: politica.action,
      is_active: politica.is_active,
    })
    setErrorForm('')
    setErroresCampo({})
    setModalAbierto(true)
  }

  async function guardar(e: React.FormEvent) {
    e.preventDefault()
    setErrorForm('')
    setErroresCampo({})

    const umbral = Number(form.threshold_count)
    const ventana = Number(form.window_days)
    const errores: Record<string, string> = {}

    if (!Number.isInteger(umbral) || umbral < 1) {
      errores.threshold_count = 'Ingresa un número entero de ocurrencias mayor o igual a 1.'
    }
    if (!Number.isInteger(ventana) || ventana < 1) {
      errores.window_days = 'Ingresa una ventana en días mayor o igual a 1.'
    }

    if (Object.keys(errores).length > 0) {
      setErroresCampo(errores)
      return
    }

    setGuardando(true)
    try {
      if (editando) {
        const actualizada = await actualizarPoliticaRecurrencia(editando.id, {
          threshold_count: umbral,
          window_days: ventana,
          action: form.action,
          is_active: form.is_active,
        })
        setPoliticas((prev) => prev.map((p) => (p.id === actualizada.id ? actualizada : p)))
      } else {
        const creada = await crearPoliticaRecurrencia({
          event_type: form.event_type || null,
          category: form.category || null,
          service_code: form.service_code || null,
          threshold_count: umbral,
          window_days: ventana,
          action: form.action,
          is_active: form.is_active,
        })
        setPoliticas((prev) => [...prev, creada])
      }
      setModalAbierto(false)
    } catch (err: unknown) {
      if (err instanceof ApiError && err.fields) setErroresCampo(err.fields)
      setErrorForm(mensajeDeError(err, 'No se pudo guardar la política de recurrencia.'))
    } finally {
      setGuardando(false)
    }
  }

  async function eliminar(politica: RecurrencePolicy) {
    setErrorAccion('')
    try {
      await eliminarPoliticaRecurrencia(politica.id)
      setPoliticas((prev) => prev.filter((p) => p.id !== politica.id))
    } catch (err: unknown) {
      setErrorAccion(mensajeDeError(err, 'No se pudo eliminar la política de recurrencia.'))
    }
  }

  const resumenAlcance = (p: RecurrencePolicy) => {
    const partes = [
      p.event_type ? TIPO_LABEL[p.event_type] : 'Cualquier tipo',
      p.category ? CATEGORIA_LABEL[p.category] : 'Cualquier categoría',
      p.service_code ?? 'Todos los servicios',
    ]
    return partes.join(' · ')
  }

  return (
    <Card>
      <CardHeader className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div className="flex items-start gap-3">
          <span className="p-2 bg-amber-50 text-amber-800 rounded-lg shrink-0" aria-hidden="true">
            <Repeat size={18} />
          </span>
          <div>
            <CardTitle>Políticas y Umbrales de Recurrencia (Reglas R3 y R7)</CardTitle>
            <CardDescription className="text-slate-600">
              Configura cuántas repeticiones (N) en T días disparan una alerta de vigilancia o la
              creación automática de un Problema.
            </CardDescription>
          </div>
        </div>
        <Button size="sm" onClick={abrirCrear}>
          <Plus size={16} aria-hidden="true" />
          Nueva política de recurrencia
        </Button>
      </CardHeader>

      <CardContent className="space-y-4">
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
            Cargando políticas de recurrencia…
          </p>
        )}

        {!cargando && errorCarga && (
          <div
            role="alert"
            className="rounded-lg border border-red-200 bg-red-50 p-4 text-xs text-red-700 space-y-2"
          >
            <p className="font-semibold">No se pudieron cargar las políticas de recurrencia.</p>
            <p>{errorCarga}</p>
            <Button size="sm" variant="outline" onClick={cargar}>
              Reintentar
            </Button>
          </div>
        )}

        {!cargando && !errorCarga && politicas.length === 0 && (
          <p className="text-sm text-slate-600 py-4 text-center">
            Aún no hay políticas de recurrencia configuradas.
          </p>
        )}

        {!cargando && !errorCarga && politicas.length > 0 && esEscritorio && (
          <div className="overflow-x-auto border border-border rounded-lg">
            <table
              aria-label="Políticas de recurrencia configuradas"
              className="w-full min-w-[680px] text-left text-sm"
            >
              <thead className="bg-slate-50 text-xs uppercase text-slate-600 border-b border-border">
                <tr>
                  <th scope="col" className="px-4 py-3">
                    Alcance (Tipo · Categoría · Servicio)
                  </th>
                  <th scope="col" className="px-4 py-3">
                    Umbral (N / T)
                  </th>
                  <th scope="col" className="px-4 py-3">
                    Acción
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
                {politicas.map((p) => (
                  <tr key={p.id}>
                    <td className="px-4 py-3 font-medium text-slate-800">{resumenAlcance(p)}</td>
                    <td className="px-4 py-3 text-slate-700">
                      {p.threshold_count} veces en {p.window_days}{' '}
                      {p.window_days === 1 ? 'día' : 'días'}
                    </td>
                    <td className="px-4 py-3">
                      <Badge variant={p.action === 'CREATE_PROBLEM' ? 'exception' : 'warning'}>
                        {ACCION_RECURRENCIA_LABEL[p.action]}
                      </Badge>
                    </td>
                    <td className="px-4 py-3">
                      <Badge variant={p.is_active ? 'success' : 'default'}>
                        {p.is_active ? 'Activa' : 'Inactiva'}
                      </Badge>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex items-center justify-end gap-1.5">
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          aria-label={`Editar política de recurrencia ${p.id}`}
                          onClick={() => abrirEditar(p)}
                        >
                          <Pencil size={14} aria-hidden="true" />
                          Editar
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          aria-label={`Eliminar política de recurrencia ${p.id}`}
                          onClick={() => void eliminar(p)}
                        >
                          <Trash2 size={14} aria-hidden="true" />
                          Eliminar
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {!cargando && !errorCarga && politicas.length > 0 && !esEscritorio && (
          <ul aria-label="Políticas de recurrencia configuradas" className="space-y-3">
            {politicas.map((p) => (
              <li
                key={p.id}
                className="rounded-xl border border-border bg-white p-4 space-y-2.5 text-sm"
              >
                <div className="flex items-start justify-between gap-2">
                  <p className="font-semibold text-slate-900">{resumenAlcance(p)}</p>
                  <Badge variant={p.is_active ? 'success' : 'default'}>
                    {p.is_active ? 'Activa' : 'Inactiva'}
                  </Badge>
                </div>
                <div className="flex flex-wrap items-center gap-2 text-xs text-slate-700">
                  <span>
                    {p.threshold_count} veces en {p.window_days}{' '}
                    {p.window_days === 1 ? 'día' : 'días'}
                  </span>
                  <Badge variant={p.action === 'CREATE_PROBLEM' ? 'exception' : 'warning'}>
                    {ACCION_RECURRENCIA_LABEL[p.action]}
                  </Badge>
                </div>
                <div className="flex items-center justify-end gap-2 pt-1">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    aria-label={`Editar política de recurrencia ${p.id}`}
                    onClick={() => abrirEditar(p)}
                  >
                    <Pencil size={14} aria-hidden="true" />
                    Editar
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    aria-label={`Eliminar política de recurrencia ${p.id}`}
                    onClick={() => void eliminar(p)}
                  >
                    <Trash2 size={14} aria-hidden="true" />
                    Eliminar
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </CardContent>

      <Modal
        open={modalAbierto}
        onClose={() => setModalAbierto(false)}
        title={
          editando
            ? `Editar política de recurrencia #${editando.id}`
            : 'Nueva política de recurrencia'
        }
        description="Un campo vacío significa «cualquiera»; la política activa más específica tiene prioridad."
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

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <Field label="Tipo de evento" htmlFor={tipoId}>
                <Select
                  id={tipoId}
                  value={form.event_type}
                  disabled={Boolean(editando)}
                  onChange={(e) =>
                    setForm((prev) => ({ ...prev, event_type: e.target.value as EventType | '' }))
                  }
                >
                  <option value="">Cualquiera</option>
                  {TIPOS.map((t) => (
                    <option key={t} value={t}>
                      {TIPO_LABEL[t]}
                    </option>
                  ))}
                </Select>
              </Field>

              <Field label="Categoría" htmlFor={categoriaId}>
                <Select
                  id={categoriaId}
                  value={form.category}
                  disabled={Boolean(editando)}
                  onChange={(e) =>
                    setForm((prev) => ({ ...prev, category: e.target.value as EventCategory | '' }))
                  }
                >
                  <option value="">Cualquiera</option>
                  {CATEGORIAS.map((c) => (
                    <option key={c} value={c}>
                      {CATEGORIA_LABEL[c]}
                    </option>
                  ))}
                </Select>
              </Field>

              <Field label="Servicio" htmlFor={servicioId}>
                <Select
                  id={servicioId}
                  value={form.service_code}
                  disabled={Boolean(editando)}
                  onChange={(e) => setForm((prev) => ({ ...prev, service_code: e.target.value }))}
                >
                  <option value="">Todos los servicios</option>
                  {servicios.map((s) => (
                    <option key={s.id} value={s.code}>
                      {s.name} ({s.code})
                    </option>
                  ))}
                </Select>
              </Field>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <Field
                label="Umbral de ocurrencias (N)"
                htmlFor={umbralId}
                required
                error={erroresCampo.threshold_count}
              >
                <Input
                  id={umbralId}
                  type="number"
                  min={1}
                  value={form.threshold_count}
                  invalid={Boolean(erroresCampo.threshold_count)}
                  aria-describedby={
                    erroresCampo.threshold_count ? `${umbralId}-description` : undefined
                  }
                  onChange={(e) =>
                    setForm((prev) => ({ ...prev, threshold_count: e.target.value }))
                  }
                />
              </Field>

              <Field
                label="Ventana de tiempo (días)"
                htmlFor={ventanaId}
                required
                error={erroresCampo.window_days}
              >
                <Input
                  id={ventanaId}
                  type="number"
                  min={1}
                  value={form.window_days}
                  invalid={Boolean(erroresCampo.window_days)}
                  aria-describedby={
                    erroresCampo.window_days ? `${ventanaId}-description` : undefined
                  }
                  onChange={(e) => setForm((prev) => ({ ...prev, window_days: e.target.value }))}
                />
              </Field>
            </div>

            <Field label="Acción al cruzar el umbral" htmlFor={accionId} required>
              <Select
                id={accionId}
                value={form.action}
                onChange={(e) =>
                  setForm((prev) => ({ ...prev, action: e.target.value as RecurrenceAction }))
                }
              >
                {ACCIONES.map((a) => (
                  <option key={a} value={a}>
                    {ACCION_RECURRENCIA_LABEL[a]}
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
                Política activa para nuevos eventos
              </label>
            </div>
          </div>

          <div className="flex flex-col-reverse gap-3 border-t border-border/50 p-5 sm:flex-row sm:justify-end">
            <Button type="button" variant="outline" onClick={() => setModalAbierto(false)}>
              Cancelar
            </Button>
            <Button type="submit" disabled={guardando}>
              {guardando
                ? 'Guardando…'
                : editando
                  ? 'Guardar Cambios'
                  : 'Crear Política de Recurrencia'}
            </Button>
          </div>
        </form>
      </Modal>
    </Card>
  )
}
