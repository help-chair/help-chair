import { useCallback, useEffect, useId, useState } from 'react'
import { Clock, Pencil, Plus, Trash2 } from 'lucide-react'
import { ApiError, mensajeDeError } from '@/api/client'
import {
  actualizarPoliticaSla,
  crearPoliticaSla,
  eliminarPoliticaSla,
  listarPoliticasSla,
} from '@/api/events'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Field, Input, Select } from '@/components/ui/form'
import { Modal } from '@/components/ui/modal'
import { formatearMinutos } from './data'
import type { BusinessService, Priority, SlaPolicy } from './types'
import { useEsEscritorio } from './useEsEscritorio'

const PRIORIDADES: Priority[] = ['P1', 'P2', 'P3', 'P4']

const PRIORIDAD_BADGE: Record<Priority, 'exception' | 'warning' | 'info' | 'default'> = {
  P1: 'exception',
  P2: 'warning',
  P3: 'info',
  P4: 'default',
}

interface SlaForm {
  service_code: string
  priority: Priority
  response_minutes: string
  resolution_minutes: string
  uses_business_hours: boolean
}

const FORM_INICIAL: SlaForm = {
  service_code: '',
  priority: 'P2',
  response_minutes: '30',
  resolution_minutes: '480',
  uses_business_hours: false,
}

interface SlaPoliciesSectionProps {
  servicios: BusinessService[]
}

export function SlaPoliciesSection({ servicios }: SlaPoliciesSectionProps) {
  const [politicas, setPoliticas] = useState<SlaPolicy[]>([])
  const [cargando, setCargando] = useState(true)
  const [errorCarga, setErrorCarga] = useState('')
  const [errorAccion, setErrorAccion] = useState('')

  const [modalAbierto, setModalAbierto] = useState(false)
  const [editando, setEditando] = useState<SlaPolicy | null>(null)
  const [form, setForm] = useState<SlaForm>(FORM_INICIAL)
  const [errorForm, setErrorForm] = useState('')
  const [erroresCampo, setErroresCampo] = useState<Record<string, string>>({})
  const [guardando, setGuardando] = useState(false)

  const esEscritorio = useEsEscritorio()
  const servicioId = useId()
  const prioridadId = useId()
  const respuestaId = useId()
  const resolucionId = useId()
  const horarioId = useId()

  const cargar = useCallback(() => {
    setCargando(true)
    setErrorCarga('')
    listarPoliticasSla().then(
      (lista) => {
        setPoliticas(Array.isArray(lista) ? lista : [])
        setCargando(false)
      },
      (err: unknown) => {
        setErrorCarga(mensajeDeError(err, 'No se pudieron cargar las políticas de SLA.'))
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

  function abrirEditar(politica: SlaPolicy) {
    setEditando(politica)
    setForm({
      service_code: politica.service_code ?? '',
      priority: politica.priority,
      response_minutes: String(politica.response_minutes),
      resolution_minutes: String(politica.resolution_minutes),
      uses_business_hours: politica.uses_business_hours,
    })
    setErrorForm('')
    setErroresCampo({})
    setModalAbierto(true)
  }

  async function guardar(e: React.FormEvent) {
    e.preventDefault()
    setErrorForm('')
    setErroresCampo({})

    const respuesta = Number(form.response_minutes)
    const resolucion = Number(form.resolution_minutes)
    const errores: Record<string, string> = {}

    if (!Number.isInteger(respuesta) || respuesta < 1) {
      errores.response_minutes = 'Ingresa un número entero de minutos mayor o igual a 1.'
    }
    if (!Number.isInteger(resolucion) || resolucion < 1) {
      errores.resolution_minutes = 'Ingresa un número entero de minutos mayor o igual a 1.'
    } else if (Number.isInteger(respuesta) && resolucion < respuesta) {
      errores.resolution_minutes = 'El tiempo de resolución no puede ser menor al de respuesta.'
    }

    if (Object.keys(errores).length > 0) {
      setErroresCampo(errores)
      return
    }

    setGuardando(true)
    try {
      if (editando) {
        const actualizada = await actualizarPoliticaSla(editando.id, {
          response_minutes: respuesta,
          resolution_minutes: resolucion,
          uses_business_hours: form.uses_business_hours,
        })
        setPoliticas((prev) => prev.map((p) => (p.id === actualizada.id ? actualizada : p)))
      } else {
        const creada = await crearPoliticaSla({
          service_code: form.service_code || null,
          priority: form.priority,
          response_minutes: respuesta,
          resolution_minutes: resolucion,
          uses_business_hours: form.uses_business_hours,
        })
        setPoliticas((prev) => [...prev, creada])
      }
      setModalAbierto(false)
    } catch (err: unknown) {
      if (err instanceof ApiError && err.fields) setErroresCampo(err.fields)
      setErrorForm(mensajeDeError(err, 'No se pudo guardar la política de SLA.'))
    } finally {
      setGuardando(false)
    }
  }

  async function eliminar(politica: SlaPolicy) {
    setErrorAccion('')
    try {
      await eliminarPoliticaSla(politica.id)
      setPoliticas((prev) => prev.filter((p) => p.id !== politica.id))
    } catch (err: unknown) {
      setErrorAccion(
        mensajeDeError(
          err,
          'No se pudo eliminar la política de SLA. Si algún evento ya la usa, modifícala en su lugar.',
        ),
      )
    }
  }

  const etiquetaAlcance = (serviceCode: string | null) =>
    serviceCode ? serviceCode : 'General (todos los servicios)'

  return (
    <Card>
      <CardHeader className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div className="flex items-start gap-3">
          <span
            className="p-2 bg-emerald-50 text-emerald-700 rounded-lg shrink-0"
            aria-hidden="true"
          >
            <Clock size={18} />
          </span>
          <div>
            <CardTitle>Políticas de SLA (Respuesta y Resolución)</CardTitle>
            <CardDescription className="text-slate-600">
              Define tiempos objetivo por prioridad (P1–P4) a nivel general o por servicio. Solo
              aplica a eventos nuevos.
            </CardDescription>
          </div>
        </div>
        <Button size="sm" onClick={abrirCrear}>
          <Plus size={16} aria-hidden="true" />
          Nueva política SLA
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
            Cargando políticas de SLA…
          </p>
        )}

        {!cargando && errorCarga && (
          <div
            role="alert"
            className="rounded-lg border border-red-200 bg-red-50 p-4 text-xs text-red-700 space-y-2"
          >
            <p className="font-semibold">No se pudieron cargar las políticas de SLA.</p>
            <p>{errorCarga}</p>
            <Button size="sm" variant="outline" onClick={cargar}>
              Reintentar
            </Button>
          </div>
        )}

        {!cargando && !errorCarga && politicas.length === 0 && (
          <p className="text-sm text-slate-600 py-4 text-center">
            Aún no hay políticas de SLA configuradas. Crea una política general o por servicio.
          </p>
        )}

        {!cargando && !errorCarga && politicas.length > 0 && esEscritorio && (
          <div className="overflow-x-auto border border-border rounded-lg">
            <table
              aria-label="Políticas de SLA configuradas"
              className="w-full min-w-[640px] text-left text-sm"
            >
              <thead className="bg-slate-50 text-xs uppercase text-slate-600 border-b border-border">
                <tr>
                  <th scope="col" className="px-4 py-3">
                    Alcance
                  </th>
                  <th scope="col" className="px-4 py-3">
                    Prioridad
                  </th>
                  <th scope="col" className="px-4 py-3">
                    Respuesta
                  </th>
                  <th scope="col" className="px-4 py-3">
                    Resolución
                  </th>
                  <th scope="col" className="px-4 py-3">
                    Calendario
                  </th>
                  <th scope="col" className="px-4 py-3 text-right">
                    Acciones
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {politicas.map((p) => (
                  <tr key={p.id}>
                    <td className="px-4 py-3 font-medium text-slate-800">
                      {etiquetaAlcance(p.service_code)}
                    </td>
                    <td className="px-4 py-3">
                      <Badge variant={PRIORIDAD_BADGE[p.priority]}>{p.priority}</Badge>
                    </td>
                    <td className="px-4 py-3 text-slate-700">
                      {formatearMinutos(p.response_minutes)}
                    </td>
                    <td className="px-4 py-3 text-slate-700">
                      {formatearMinutos(p.resolution_minutes)}
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-600">
                      {p.uses_business_hours ? 'Horario laboral' : '24×7'}
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex items-center justify-end gap-1.5">
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          aria-label={`Editar política SLA ${etiquetaAlcance(p.service_code)} ${p.priority}`}
                          onClick={() => abrirEditar(p)}
                        >
                          <Pencil size={14} aria-hidden="true" />
                          Editar
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          aria-label={`Eliminar política SLA ${etiquetaAlcance(p.service_code)} ${p.priority}`}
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
          <ul aria-label="Políticas de SLA configuradas" className="space-y-3">
            {politicas.map((p) => (
              <li
                key={p.id}
                className="rounded-xl border border-border bg-white p-4 space-y-2.5 text-sm"
              >
                <div className="flex items-center justify-between gap-2">
                  <p className="font-semibold text-slate-900">{etiquetaAlcance(p.service_code)}</p>
                  <Badge variant={PRIORIDAD_BADGE[p.priority]}>{p.priority}</Badge>
                </div>
                <div className="grid grid-cols-2 gap-2 text-xs text-slate-600">
                  <p>
                    <span className="font-semibold text-slate-700">Respuesta:</span>{' '}
                    {formatearMinutos(p.response_minutes)}
                  </p>
                  <p>
                    <span className="font-semibold text-slate-700">Resolución:</span>{' '}
                    {formatearMinutos(p.resolution_minutes)}
                  </p>
                </div>
                <p className="text-xs text-slate-600">
                  Calendario: {p.uses_business_hours ? 'Horario laboral' : '24×7'}
                </p>
                <div className="flex items-center justify-end gap-2 pt-1">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    aria-label={`Editar política SLA ${etiquetaAlcance(p.service_code)} ${p.priority}`}
                    onClick={() => abrirEditar(p)}
                  >
                    <Pencil size={14} aria-hidden="true" />
                    Editar
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    aria-label={`Eliminar política SLA ${etiquetaAlcance(p.service_code)} ${p.priority}`}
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
            ? `Editar política SLA: ${etiquetaAlcance(editando.service_code)} (${editando.priority})`
            : 'Nueva política de SLA'
        }
        description="Única por combinación de servicio y prioridad. Los eventos existentes conservan su SLA original."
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

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <Field
                label="Servicio"
                htmlFor={servicioId}
                hint={
                  editando
                    ? 'El servicio no se puede cambiar al editar.'
                    : 'Deja vacío para política general.'
                }
                error={erroresCampo.service_code}
              >
                <Select
                  id={servicioId}
                  value={form.service_code}
                  disabled={Boolean(editando)}
                  onChange={(e) => setForm((prev) => ({ ...prev, service_code: e.target.value }))}
                >
                  <option value="">General (todos los servicios)</option>
                  {servicios.map((s) => (
                    <option key={s.id} value={s.code}>
                      {s.name} ({s.code})
                    </option>
                  ))}
                </Select>
              </Field>

              <Field
                label="Prioridad"
                htmlFor={prioridadId}
                required={!editando}
                hint={editando ? 'La prioridad no se puede cambiar al editar.' : undefined}
                error={erroresCampo.priority}
              >
                <Select
                  id={prioridadId}
                  value={form.priority}
                  disabled={Boolean(editando)}
                  onChange={(e) =>
                    setForm((prev) => ({ ...prev, priority: e.target.value as Priority }))
                  }
                >
                  {PRIORIDADES.map((p) => (
                    <option key={p} value={p}>
                      {p}
                    </option>
                  ))}
                </Select>
              </Field>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <Field
                label="Tiempo de respuesta (minutos)"
                htmlFor={respuestaId}
                required
                error={erroresCampo.response_minutes}
              >
                <Input
                  id={respuestaId}
                  type="number"
                  min={1}
                  value={form.response_minutes}
                  invalid={Boolean(erroresCampo.response_minutes)}
                  aria-describedby={
                    erroresCampo.response_minutes ? `${respuestaId}-description` : undefined
                  }
                  onChange={(e) =>
                    setForm((prev) => ({ ...prev, response_minutes: e.target.value }))
                  }
                />
              </Field>

              <Field
                label="Tiempo de resolución (minutos)"
                htmlFor={resolucionId}
                required
                error={erroresCampo.resolution_minutes}
              >
                <Input
                  id={resolucionId}
                  type="number"
                  min={1}
                  value={form.resolution_minutes}
                  invalid={Boolean(erroresCampo.resolution_minutes)}
                  aria-describedby={
                    erroresCampo.resolution_minutes ? `${resolucionId}-description` : undefined
                  }
                  onChange={(e) =>
                    setForm((prev) => ({ ...prev, resolution_minutes: e.target.value }))
                  }
                />
              </Field>
            </div>

            <div className="flex items-center gap-2">
              <input
                id={horarioId}
                type="checkbox"
                checked={form.uses_business_hours}
                onChange={(e) =>
                  setForm((prev) => ({ ...prev, uses_business_hours: e.target.checked }))
                }
                className="h-4 w-4 rounded border-border text-primary focus-visible:ring-2 focus-visible:ring-ring"
              />
              <label htmlFor={horarioId} className="text-sm text-slate-700">
                Usar horario laboral (sin marcar = calendario 24×7)
              </label>
            </div>
          </div>

          <div className="flex flex-col-reverse gap-3 border-t border-border/50 p-5 sm:flex-row sm:justify-end">
            <Button type="button" variant="outline" onClick={() => setModalAbierto(false)}>
              Cancelar
            </Button>
            <Button type="submit" disabled={guardando}>
              {guardando ? 'Guardando…' : editando ? 'Guardar Cambios' : 'Crear Política SLA'}
            </Button>
          </div>
        </form>
      </Modal>
    </Card>
  )
}
