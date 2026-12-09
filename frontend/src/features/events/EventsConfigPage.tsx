import { useCallback, useEffect, useId, useState } from 'react'
import { Pencil, Plus, ServerCog, Trash2 } from 'lucide-react'
import { ApiError, mensajeDeError } from '@/api/client'
import {
  actualizarCeldaMatriz,
  actualizarServicio,
  crearServicio,
  eliminarServicio,
  listarServicios,
  obtenerMatrizPrioridad,
} from '@/api/events'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Field, Input, Select, Textarea } from '@/components/ui/form'
import { Modal } from '@/components/ui/modal'
import { IMPORTANCIA_SERVICIO_LABEL, IMPACTO_URGENCIA_LABEL } from './data'
import type {
  BusinessService,
  Impact,
  Priority,
  PriorityMatrixCell,
  ServiceImportance,
  Urgency,
} from './types'
import { EventSourcesSection } from './EventSourcesSection'
import { RecurrencePoliciesSection } from './RecurrencePoliciesSection'
import { SlaPoliciesSection } from './SlaPoliciesSection'
import { useEsEscritorio } from './useEsEscritorio'

const IMPACTOS: Impact[] = ['HIGH', 'MEDIUM', 'LOW']
const URGENCIAS: Urgency[] = ['HIGH', 'MEDIUM', 'LOW']
const PRIORIDADES: Priority[] = ['P1', 'P2', 'P3', 'P4']
const IMPORTANCIAS: ServiceImportance[] = ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW']

const IMPORTANCIA_BADGE: Record<ServiceImportance, 'exception' | 'warning' | 'info' | 'default'> = {
  CRITICAL: 'exception',
  HIGH: 'warning',
  MEDIUM: 'info',
  LOW: 'default',
}

const CODE_REGEX = /^[-a-zA-Z0-9_]+$/

interface ServicioForm {
  code: string
  name: string
  description: string
  importance: ServiceImportance
  owner_department_ref: string
  is_active: boolean
}

const FORM_INICIAL: ServicioForm = {
  code: '',
  name: '',
  description: '',
  importance: 'MEDIUM',
  owner_department_ref: '',
  is_active: true,
}

export function EventsConfigPage() {
  const [servicios, setServicios] = useState<BusinessService[]>([])
  const [matriz, setMatriz] = useState<PriorityMatrixCell[]>([])
  const [cargando, setCargando] = useState(true)
  const [errorCarga, setErrorCarga] = useState('')

  const [modalAbierto, setModalAbierto] = useState(false)
  const [editando, setEditando] = useState<BusinessService | null>(null)
  const [form, setForm] = useState<ServicioForm>(FORM_INICIAL)
  const [errorForm, setErrorForm] = useState('')
  const [erroresCampo, setErroresCampo] = useState<Record<string, string>>({})
  const [guardandoServicio, setGuardandoServicio] = useState(false)

  const [errorAccion, setErrorAccion] = useState('')
  const [avisoMatriz, setAvisoMatriz] = useState('')
  const [guardandoCelda, setGuardandoCelda] = useState<string | null>(null)
  const esEscritorio = useEsEscritorio()

  const codeId = useId()
  const nameId = useId()
  const importanceId = useId()
  const deptId = useId()
  const descId = useId()
  const activeId = useId()

  const cargar = useCallback(() => {
    setCargando(true)
    setErrorCarga('')
    Promise.all([listarServicios({ limit: 100, offset: 0 }), obtenerMatrizPrioridad()]).then(
      ([paginaServicios, paginaMatriz]) => {
        setServicios(paginaServicios.results)
        setMatriz(paginaMatriz.items)
        setCargando(false)
      },
      (err: unknown) => {
        setErrorCarga(
          mensajeDeError(err, 'No se pudo cargar la configuración de Eventos del tenant.'),
        )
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

  function abrirEditar(servicio: BusinessService) {
    setEditando(servicio)
    setForm({
      code: servicio.code,
      name: servicio.name,
      description: servicio.description ?? '',
      importance: servicio.importance,
      owner_department_ref: servicio.owner_department_ref ?? '',
      is_active: servicio.is_active,
    })
    setErrorForm('')
    setErroresCampo({})
    setModalAbierto(true)
  }

  async function guardarServicio(e: React.FormEvent) {
    e.preventDefault()
    const errores: Record<string, string> = {}
    const codigo = form.code.trim()
    const nombre = form.name.trim()

    if (!editando) {
      if (!codigo) errores.code = 'Ingresa un código único para el servicio.'
      else if (!CODE_REGEX.test(codigo)) {
        errores.code = 'Solo letras, números, guiones y guiones bajos.'
      }
    }
    if (!nombre) errores.name = 'Ingresa el nombre del servicio.'

    if (Object.keys(errores).length > 0) {
      setErroresCampo(errores)
      return
    }

    setGuardandoServicio(true)
    setErrorForm('')
    setErroresCampo({})
    try {
      const departamento = form.owner_department_ref.trim() || null
      if (editando) {
        const actualizado = await actualizarServicio(editando.id, {
          name: nombre,
          description: form.description.trim(),
          importance: form.importance,
          owner_department_ref: departamento,
          is_active: form.is_active,
        })
        setServicios((prev) => prev.map((s) => (s.id === actualizado.id ? actualizado : s)))
      } else {
        const creado = await crearServicio({
          code: codigo,
          name: nombre,
          description: form.description.trim(),
          importance: form.importance,
          owner_department_ref: departamento,
          is_active: form.is_active,
        })
        setServicios((prev) => [...prev, creado])
      }
      setModalAbierto(false)
    } catch (err: unknown) {
      if (err instanceof ApiError && err.fields) {
        setErroresCampo(err.fields)
      }
      setErrorForm(mensajeDeError(err, 'No se pudo guardar el servicio.'))
    } finally {
      setGuardandoServicio(false)
    }
  }

  async function borrarServicio(servicio: BusinessService) {
    setErrorAccion('')
    try {
      await eliminarServicio(servicio.id)
      setServicios((prev) => prev.filter((s) => s.id !== servicio.id))
    } catch (err: unknown) {
      setErrorAccion(
        mensajeDeError(
          err,
          `No se pudo eliminar "${servicio.name}". Verifica que no esté en uso por eventos o políticas.`,
        ),
      )
    }
  }

  async function cambiarPrioridadCelda(impact: Impact, urgency: Urgency, priority: Priority) {
    const clave = `${impact}-${urgency}`
    setGuardandoCelda(clave)
    setAvisoMatriz('')
    setErrorAccion('')
    try {
      const actualizada = await actualizarCeldaMatriz(impact, urgency, priority)
      setMatriz((prev) =>
        prev.map((c) => (c.impact === impact && c.urgency === urgency ? actualizada : c)),
      )
      setAvisoMatriz(
        `Prioridad actualizada a ${priority} para Impacto ${IMPACTO_URGENCIA_LABEL[impact]} / Urgencia ${IMPACTO_URGENCIA_LABEL[urgency]}.`,
      )
    } catch (err: unknown) {
      setErrorAccion(mensajeDeError(err, 'No se pudo actualizar la celda de la matriz.'))
    } finally {
      setGuardandoCelda(null)
    }
  }

  function valorCelda(impact: Impact, urgency: Urgency): Priority {
    return matriz.find((c) => c.impact === impact && c.urgency === urgency)?.priority ?? 'P3'
  }

  return (
    <div className="space-y-6">
      <div className="bg-white border border-border p-6 rounded-xl shadow-sm flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <span className="p-2 bg-indigo-50 text-indigo-700 rounded-lg" aria-hidden="true">
              <ServerCog size={20} />
            </span>
            <h3 className="text-xl font-bold text-slate-900">
              Configuración Operativa de la Empresa (Tenant)
            </h3>
          </div>
          <p className="text-sm text-slate-600 mt-1 max-w-3xl">
            Administra el catálogo de servicios de negocio y la matriz Impacto × Urgencia usados por
            Eventos para calcular prioridades y clasificar alertas.
          </p>
        </div>
        <Badge variant="outline" className="text-xs">
          Solo Administrador
        </Badge>
      </div>

      {errorCarga && (
        <div
          role="alert"
          className="rounded-xl border border-red-200 bg-red-50 p-6 text-sm text-red-700"
        >
          <p className="font-semibold">No se pudo cargar la configuración.</p>
          <p className="mt-1 text-xs">{errorCarga}</p>
          <Button size="sm" variant="outline" className="mt-3" onClick={cargar}>
            Reintentar
          </Button>
        </div>
      )}

      {errorAccion && (
        <div
          role="alert"
          className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700"
        >
          {errorAccion}
        </div>
      )}

      {!errorCarga && cargando && (
        <div role="status" aria-live="polite" className="p-8 text-center text-sm text-slate-600">
          Cargando catálogo de servicios y matriz de prioridad…
        </div>
      )}

      {!errorCarga && !cargando && (
        <>
          {/* Catálogo de Servicios de Negocio */}
          <Card>
            <CardHeader className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div>
                <CardTitle>Catálogo de Servicios de Negocio</CardTitle>
                <CardDescription className="text-slate-600">
                  Define los servicios del tenant y su importancia crítica para el negocio.
                </CardDescription>
              </div>
              <Button type="button" size="sm" onClick={abrirCrear}>
                <Plus size={16} aria-hidden="true" />
                Nuevo servicio
              </Button>
            </CardHeader>
            <CardContent className="p-0">
              {esEscritorio ? (
                <div className="overflow-x-auto">
                  <table
                    aria-label="Catálogo de servicios de negocio"
                    className="w-full min-w-[640px] text-left text-sm"
                  >
                    <thead className="bg-slate-50 text-slate-600 text-xs uppercase border-y border-border">
                      <tr>
                        <th scope="col" className="px-6 py-3 font-semibold">
                          Código
                        </th>
                        <th scope="col" className="px-6 py-3 font-semibold">
                          Servicio
                        </th>
                        <th scope="col" className="px-6 py-3 font-semibold">
                          Importancia
                        </th>
                        <th scope="col" className="px-6 py-3 font-semibold">
                          Departamento
                        </th>
                        <th scope="col" className="px-6 py-3 font-semibold">
                          Estado
                        </th>
                        <th scope="col" className="px-6 py-3 font-semibold text-right">
                          Acciones
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {servicios.map((srv) => (
                        <tr key={srv.id} className="hover:bg-slate-50/80 transition-colors">
                          <td className="px-6 py-3.5 font-mono text-xs font-semibold text-slate-800">
                            {srv.code}
                          </td>
                          <td className="px-6 py-3.5">
                            <p className="font-medium text-slate-900">{srv.name}</p>
                            {srv.description && (
                              <p className="text-xs text-slate-600 mt-0.5">{srv.description}</p>
                            )}
                          </td>
                          <td className="px-6 py-3.5">
                            <Badge variant={IMPORTANCIA_BADGE[srv.importance]}>
                              {IMPORTANCIA_SERVICIO_LABEL[srv.importance]}
                            </Badge>
                          </td>
                          <td className="px-6 py-3.5 text-xs text-slate-600">
                            {srv.owner_department_ref ?? '—'}
                          </td>
                          <td className="px-6 py-3.5">
                            <Badge variant={srv.is_active ? 'success' : 'outline'}>
                              {srv.is_active ? 'Activo' : 'Inactivo'}
                            </Badge>
                          </td>
                          <td className="px-6 py-3.5 text-right whitespace-nowrap space-x-2">
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              aria-label={`Editar servicio ${srv.name}`}
                              onClick={() => abrirEditar(srv)}
                            >
                              <Pencil size={14} aria-hidden="true" />
                              Editar
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant="ghost"
                              aria-label={`Eliminar servicio ${srv.name}`}
                              onClick={() => borrarServicio(srv)}
                            >
                              <Trash2 size={14} aria-hidden="true" />
                              Eliminar
                            </Button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <ul
                  aria-label="Catálogo de servicios de negocio"
                  className="divide-y divide-slate-100 border-t border-border"
                >
                  {servicios.map((srv) => (
                    <li key={srv.id} className="p-4 space-y-2.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-mono text-xs font-semibold text-slate-800">
                          {srv.code}
                        </span>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge variant={IMPORTANCIA_BADGE[srv.importance]}>
                            {IMPORTANCIA_SERVICIO_LABEL[srv.importance]}
                          </Badge>
                          <Badge variant={srv.is_active ? 'success' : 'outline'}>
                            {srv.is_active ? 'Activo' : 'Inactivo'}
                          </Badge>
                        </div>
                      </div>
                      <div>
                        <p className="font-medium text-slate-900">{srv.name}</p>
                        {srv.description && (
                          <p className="text-xs text-slate-600 mt-0.5">{srv.description}</p>
                        )}
                        <p className="text-xs text-slate-600 mt-1">
                          Departamento: {srv.owner_department_ref ?? '—'}
                        </p>
                      </div>
                      <div className="flex flex-wrap justify-end gap-2 pt-1">
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          aria-label={`Editar servicio ${srv.name}`}
                          onClick={() => abrirEditar(srv)}
                        >
                          <Pencil size={14} aria-hidden="true" />
                          Editar
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          aria-label={`Eliminar servicio ${srv.name}`}
                          onClick={() => borrarServicio(srv)}
                        >
                          <Trash2 size={14} aria-hidden="true" />
                          Eliminar
                        </Button>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
              {servicios.length === 0 && (
                <p className="p-6 text-center text-sm text-slate-600">
                  No hay servicios registrados todavía. Crea el primero con «Nuevo servicio».
                </p>
              )}
            </CardContent>
          </Card>

          {/* Matriz de Prioridad 3x3 */}
          <Card>
            <CardHeader>
              <CardTitle>Matriz de Prioridad (Impacto × Urgencia)</CardTitle>
              <CardDescription className="text-slate-600">
                Cada cambio se guarda automáticamente en el servicio de Eventos.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="overflow-x-auto">
                <table
                  aria-label="Matriz de prioridad Impacto por Urgencia"
                  className="w-full min-w-[540px] text-sm border border-border rounded-lg overflow-hidden"
                >
                  <thead className="bg-slate-50 text-slate-600 text-xs uppercase border-b border-border">
                    <tr>
                      <th scope="col" className="px-4 py-3 text-left font-semibold">
                        Impacto \ Urgencia
                      </th>
                      {URGENCIAS.map((urg) => (
                        <th key={urg} scope="col" className="px-4 py-3 text-left font-semibold">
                          Urgencia {IMPACTO_URGENCIA_LABEL[urg]}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {IMPACTOS.map((imp) => (
                      <tr key={imp}>
                        <th
                          scope="row"
                          className="px-4 py-3 font-semibold text-slate-800 bg-slate-50/50 text-left"
                        >
                          Impacto {IMPACTO_URGENCIA_LABEL[imp]}
                        </th>
                        {URGENCIAS.map((urg) => {
                          const clave = `${imp}-${urg}`
                          return (
                            <td key={clave} className="px-4 py-3">
                              <select
                                aria-label={`Prioridad para Impacto ${IMPACTO_URGENCIA_LABEL[imp]} y Urgencia ${IMPACTO_URGENCIA_LABEL[urg]}`}
                                value={valorCelda(imp, urg)}
                                disabled={guardandoCelda === clave}
                                onChange={(e) =>
                                  cambiarPrioridadCelda(imp, urg, e.target.value as Priority)
                                }
                                className="w-full rounded-lg border border-border bg-white px-3 py-1.5 text-sm text-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60"
                              >
                                {PRIORIDADES.map((p) => (
                                  <option key={p} value={p}>
                                    {p}
                                  </option>
                                ))}
                              </select>
                            </td>
                          )
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p role="status" aria-live="polite" className="text-xs text-slate-600 min-h-4">
                {avisoMatriz}
              </p>
            </CardContent>
          </Card>

          {/* Políticas de SLA y Umbrales de Recurrencia (#333 / #156) */}
          <SlaPoliciesSection servicios={servicios} />
          <RecurrencePoliciesSection servicios={servicios} />

          {/* Fuentes de Eventos y Claves de API (Contrato v1.3, #525) */}
          <EventSourcesSection />
        </>
      )}

      <Modal
        open={modalAbierto}
        onClose={() => setModalAbierto(false)}
        title={editando ? `Editar servicio: ${editando.name}` : 'Nuevo servicio de negocio'}
        description="Los cambios aplican al enrutamiento y cálculo de prioridad del tenant."
      >
        <form onSubmit={guardarServicio} className="flex min-h-0 flex-1 flex-col">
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
              label="Código"
              htmlFor={codeId}
              required={!editando}
              hint={editando ? 'El código es inmutable una vez creado.' : 'Ejemplo: gateway-pagos'}
              error={erroresCampo.code}
            >
              <Input
                id={codeId}
                data-autofocus={!editando || undefined}
                value={form.code}
                disabled={Boolean(editando)}
                invalid={Boolean(erroresCampo.code)}
                aria-describedby={`${codeId}-description`}
                onChange={(e) => setForm((prev) => ({ ...prev, code: e.target.value }))}
              />
            </Field>

            <Field label="Nombre" htmlFor={nameId} required error={erroresCampo.name}>
              <Input
                id={nameId}
                data-autofocus={Boolean(editando) || undefined}
                value={form.name}
                invalid={Boolean(erroresCampo.name)}
                aria-describedby={erroresCampo.name ? `${nameId}-description` : undefined}
                onChange={(e) => setForm((prev) => ({ ...prev, name: e.target.value }))}
              />
            </Field>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <Field label="Importancia" htmlFor={importanceId}>
                <Select
                  id={importanceId}
                  value={form.importance}
                  onChange={(e) =>
                    setForm((prev) => ({
                      ...prev,
                      importance: e.target.value as ServiceImportance,
                    }))
                  }
                >
                  {IMPORTANCIAS.map((imp) => (
                    <option key={imp} value={imp}>
                      {IMPORTANCIA_SERVICIO_LABEL[imp]}
                    </option>
                  ))}
                </Select>
              </Field>

              <Field label="Departamento responsable" htmlFor={deptId}>
                <Input
                  id={deptId}
                  value={form.owner_department_ref}
                  placeholder="Ej. finanzas"
                  onChange={(e) =>
                    setForm((prev) => ({ ...prev, owner_department_ref: e.target.value }))
                  }
                />
              </Field>
            </div>

            <Field label="Descripción" htmlFor={descId}>
              <Textarea
                id={descId}
                rows={3}
                value={form.description}
                onChange={(e) => setForm((prev) => ({ ...prev, description: e.target.value }))}
              />
            </Field>

            <div className="flex items-center gap-2">
              <input
                id={activeId}
                type="checkbox"
                checked={form.is_active}
                onChange={(e) => setForm((prev) => ({ ...prev, is_active: e.target.checked }))}
                className="h-4 w-4 rounded border-border text-primary focus-visible:ring-2 focus-visible:ring-ring"
              />
              <label htmlFor={activeId} className="text-sm text-slate-700">
                Servicio activo para recibir eventos
              </label>
            </div>
          </div>

          <div className="flex flex-col-reverse gap-3 border-t border-border/50 p-5 sm:flex-row sm:justify-end">
            <Button type="button" variant="outline" onClick={() => setModalAbierto(false)}>
              Cancelar
            </Button>
            <Button type="submit" disabled={guardandoServicio}>
              {guardandoServicio ? 'Guardando…' : editando ? 'Guardar Cambios' : 'Crear Servicio'}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
