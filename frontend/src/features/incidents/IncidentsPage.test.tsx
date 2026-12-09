import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { Impact, Incident, IncidentEscalation, IncidentStatus, Urgency } from '@/api/incidents'
import { IncidentsPage } from './IncidentsPage'

// Backend falso con la forma de contracts/incidents/openapi.yaml y las transiciones de
// services/incidents/incidents/models.py. La página pasa por el cliente HTTP real.

const BASE = '/api/incidents/v1/incidents/'
const ESCALAMIENTOS = '/api/incidents/v1/escalations/'
const PROBLEMAS = '/api/problems/v1/problemas/'
const NIVEL: Record<string, 1 | 2 | 3> = { 'nivel-1': 1, 'nivel-2': 2, 'nivel-3': 3 }

const TRANSICIONES: Record<IncidentStatus, IncidentStatus[]> = {
  nuevo: ['asignado', 'rechazado', 'cancelado'],
  asignado: ['en_proceso', 'en_espera', 'rechazado', 'cancelado'],
  en_proceso: ['en_espera', 'resuelto', 'cancelado'],
  en_espera: ['en_proceso', 'cancelado'],
  resuelto: ['cerrado', 'reabierto'],
  reabierto: ['asignado', 'en_proceso'],
  cerrado: [],
  rechazado: [],
  cancelado: [],
}

const PESO = { alto: 0, medio: 1, bajo: 2, alta: 0, media: 1, baja: 2 }

function prioridad(impact: Impact, urgency: Urgency): Incident['priority'] {
  return (['P1', 'P2', 'P3', 'P4', 'P4'] as const)[PESO[impact] + PESO[urgency]]
}

/** Hora del 17-nov-2026 en ISO, para que coincida con el reloj fijo de las pruebas. */
function a(horas: number, minutos: number) {
  return new Date(2026, 10, 17, horas, minutos).toISOString()
}

function incidente(
  id: number,
  datos: Partial<Incident> & Pick<Incident, 'impact' | 'urgency' | 'created_at'>,
): Incident {
  return {
    id,
    code: `INC-${String(id).padStart(6, '0')}`,
    title: datos.description ?? 'Falla',
    reported_by: 'A-1000',
    status: 'nuevo',
    priority: prioridad(datos.impact, datos.urgency),
    assignment_group: 'nivel-1',
    updated_at: datos.created_at,
    ...datos,
  }
}

function json(datos: unknown, status = 200) {
  return new Response(JSON.stringify(datos), { status })
}

interface Llamada {
  method: string
  url: string
  body?: Record<string, unknown>
}

function servidorFalso(opciones: { fallar?: (llamada: Llamada) => Response | null } = {}) {
  const incidentes = new Map<number, Incident>(
    [
      incidente(49, {
        impact: 'alto',
        urgency: 'alta',
        created_at: a(11, 15),
        reported_by: 'A-1021',
        description: 'Sin acceso al sistema escolar',
      }),
      incidente(48, {
        impact: 'medio',
        urgency: 'media',
        created_at: a(11, 10),
        status: 'asignado',
        assigned_to: 'usr-002',
        assignment_group: 'nivel-2',
        updated_at: a(11, 30),
        description: 'Impresora del laboratorio no responde',
      }),
      incidente(47, {
        impact: 'bajo',
        urgency: 'baja',
        created_at: a(11, 2),
        status: 'cerrado',
        closed_at: a(11, 40),
        description: 'Solicitud de licencia de software',
      }),
      incidente(46, {
        impact: 'alto',
        urgency: 'alta',
        created_at: a(10, 55),
        status: 'en_proceso',
        assigned_to: 'usr-003',
        assignment_group: 'nivel-3',
        updated_at: a(11, 58),
        description: 'Servidor de base de datos caído',
        affected_service: 'base-datos',
        sla_due_at: a(13, 0),
      }),
      incidente(45, {
        impact: 'alto',
        urgency: 'media',
        created_at: a(10, 48),
        status: 'en_proceso',
        assigned_to: 'usr-002',
        assignment_group: 'nivel-2',
        updated_at: a(11, 45),
        description: 'Wi-Fi caído en el edificio B',
        sla_due_at: a(12, 0),
      }),
      incidente(44, {
        impact: 'medio',
        urgency: 'media',
        created_at: a(10, 30),
        status: 'cerrado',
        closed_at: a(11, 20),
        description: 'Correo institucional no envía mensajes',
      }),
    ].map((inc) => [inc.id, inc]),
  )
  const llamadas: Llamada[] = []
  const problemas: Record<string, unknown>[] = []
  // El servicio registra un escalamiento cada vez que un incidente sube de nivel.
  const escalamientos: IncidentEscalation[] = []
  const escalar = (inc: Incident, nivel: 1 | 2 | 3, fecha: string) =>
    escalamientos.unshift({
      id: 900 + escalamientos.length,
      incident: inc.id,
      incident_code: inc.code,
      level: nivel,
      reason: 'Escalado desde la mesa de servicio',
      escalated_by: 'A-1000',
      automatic: false,
      escalated_at: fecha,
      called_at: null,
    })
  for (const inc of incidentes.values()) {
    const nivel = NIVEL[inc.assignment_group ?? 'nivel-1']
    if (
      nivel > 1 &&
      !['cerrado', 'resuelto', 'cancelado', 'rechazado'].includes(inc.status ?? '')
    ) {
      escalar(inc, nivel, inc.updated_at)
    }
  }

  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const llamada: Llamada = {
      method: init?.method ?? 'GET',
      url: String(input),
      body: init?.body ? JSON.parse(String(init.body)) : undefined,
    }
    llamadas.push(llamada)
    const fallo = opciones.fallar?.(llamada)
    if (fallo) return fallo

    if (llamada.method === 'GET' && llamada.url === BASE) {
      const results = [...incidentes.values()]
      return json({ count: results.length, next: null, previous: null, results })
    }
    if (llamada.method === 'GET' && llamada.url.startsWith(ESCALAMIENTOS)) {
      const query = new URL(llamada.url, 'http://x').searchParams
      const results = escalamientos.filter(
        (esc) =>
          (!query.get('incident') || esc.incident === Number(query.get('incident'))) &&
          (query.get('pending') !== 'true' || !esc.called_at),
      )
      return json({ count: results.length, next: null, previous: null, results })
    }
    const llamado = /\/escalations\/(\d+)\/mark-called\/$/.exec(llamada.url)
    if (llamada.method === 'POST' && llamado) {
      const esc = escalamientos.find((item) => item.id === Number(llamado[1]))
      if (!esc) return json({ codigo: 'no_encontrado', detalle: 'No existe.' }, 404)
      esc.called_at = new Date().toISOString()
      return json(esc)
    }
    if (llamada.method === 'POST' && llamada.url === PROBLEMAS) {
      problemas.push(llamada.body ?? {})
      return json({ id: 70 + problemas.length, estado: 'registrado', ...llamada.body }, 201)
    }
    const vinculo = /\/problemas\/(\d+)\/incidentes\/$/.exec(llamada.url)
    if (llamada.method === 'POST' && vinculo) {
      return json({ incidente_id: (llamada.body as { incidente_id: string }).incidente_id }, 201)
    }
    if (llamada.method === 'POST' && llamada.url === BASE) {
      const body = llamada.body as Pick<Incident, 'impact' | 'urgency'> & Partial<Incident>
      const nuevo = incidente(50, { ...body, created_at: new Date().toISOString() })
      incidentes.set(50, nuevo)
      return json(nuevo, 201)
    }
    const id = Number(/\/incidents\/(\d+)\/$/.exec(llamada.url)?.[1])
    const actual = incidentes.get(id)
    if (llamada.method === 'PATCH' && actual) {
      const cambios = llamada.body as Partial<Incident>
      if (cambios.status && cambios.status !== actual.status) {
        if (!TRANSICIONES[actual.status ?? 'nuevo'].includes(cambios.status)) {
          return json(
            { status: [`No se puede pasar de «${actual.status}» a «${cambios.status}».`] },
            400,
          )
        }
        if (cambios.status === 'asignado' && !(cambios.assigned_to ?? actual.assigned_to)) {
          return json({ assigned_to: ['Para pasar a «asignado» hace falta un agente.'] }, 400)
        }
      }
      const ahora = new Date().toISOString()
      const actualizado: Incident = {
        ...actual,
        ...cambios,
        updated_at: ahora,
        ...(cambios.status === 'resuelto' && { resolved_at: ahora }),
        ...(cambios.status === 'cerrado' && { closed_at: ahora }),
      }
      const antes = NIVEL[actual.assignment_group ?? 'nivel-1']
      const despues = NIVEL[actualizado.assignment_group ?? 'nivel-1']
      actualizado.support_level = Math.max(antes, despues) as 1 | 2 | 3
      if (despues > antes) escalar(actualizado, despues, ahora)
      incidentes.set(id, actualizado)
      return json(actualizado)
    }
    return json({ detail: 'No encontrado.' }, 404)
  })

  return { incidentes, llamadas, escalamientos, problemas }
}

// Reloj fijo a las 12:10 para que los datos coincidan con el diseño en Figma
// (INC-000049 a las 11:15, escalamientos «hace 12/25/40 min»). Solo se simula `Date`.
beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date(2026, 10, 17, 12, 10))
})

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

/** Simula el ancho de la ventana para `matchMedia` (jsdom no tiene media queries). */
function pantalla(ancho: number) {
  return (query: string) => ({
    matches: ancho >= Number(/min-width:\s*(\d+)px/.exec(query)?.[1] ?? 0),
    media: query,
    onchange: null,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => false,
  })
}

function row(ticketId: string) {
  const found = screen
    .getAllByRole('row')
    .find((element) => within(element).queryByText(ticketId) !== null)
  if (!found) throw new Error(`No hay fila para ${ticketId}`)
  return found
}

function metric(label: string) {
  return screen.getByText(label).parentElement!
}

/** Renderiza la página y espera a que la lista llegue del servicio. */
async function renderCargado(props: { agenteId?: string } = {}) {
  render(<IncidentsPage {...props} />)
  await screen.findByText('INC-000049')
}

async function openModal() {
  const user = userEvent.setup()
  await renderCargado()
  await user.click(screen.getByRole('button', { name: 'Nuevo ticket' }))
  return { user, dialog: screen.getByRole('dialog', { name: 'Abrir ticket' }) }
}

describe('IncidentsPage', () => {
  it('muestra los indicadores y los incidentes que devuelve el servicio', async () => {
    servidorFalso()
    await renderCargado()

    expect(within(metric('Tickets abiertos')).getByText('4')).toBeInTheDocument()
    expect(
      within(metric('Tickets abiertos')).getByText('1 nuevo en la última hora'),
    ).toBeInTheDocument()
    expect(within(metric('Tickets cerrados')).getByText('2')).toBeInTheDocument()
    expect(within(metric('Críticos activos')).getByText('2')).toBeInTheDocument()
    expect(within(metric('Escalados')).getByText('3')).toBeInTheDocument()
    expect(within(metric('Escalados')).getByText('1 en Nivel 3')).toBeInTheDocument()
    expect(within(row('INC-000049')).getByText('11:15')).toBeInTheDocument()
    expect(screen.getByText('3 pendientes de llamada')).toBeInTheDocument()
    expect(screen.getByText(/al jefe de área · hace 12 min/)).toBeInTheDocument()
  })

  it('sin conexión muestra el error y se recupera al reintentar', async () => {
    const user = userEvent.setup()
    vi.spyOn(globalThis, 'fetch').mockRejectedValueOnce(new TypeError('Failed to fetch'))
    render(<IncidentsPage />)

    const alerta = await screen.findByRole('alert')
    expect(alerta).toHaveTextContent('No se pudieron cargar los incidentes.')
    expect(alerta).toHaveTextContent('No hay conexión con el servicio')

    servidorFalso()
    await user.click(within(alerta).getByRole('button', { name: 'Reintentar' }))
    expect(await screen.findByText('INC-000049')).toBeInTheDocument()
  })

  it('escala un ticket: reasigna el grupo en el servicio y pide llamar a un supervisor', async () => {
    const user = userEvent.setup()
    const { llamadas } = servidorFalso()
    await renderCargado()

    await user.click(screen.getByRole('button', { name: 'Escalar INC-000049' }))

    await waitFor(() => expect(within(row('INC-000049')).getByText('Nivel 2')).toBeInTheDocument())
    expect(llamadas.filter((l) => l.method === 'PATCH')).toEqual([
      { method: 'PATCH', url: `${BASE}49/`, body: { assignment_group: 'nivel-2' } },
    ])
    expect(llamadas.at(-1)).toMatchObject({
      method: 'GET',
      url: `${ESCALAMIENTOS}?incident=49&pending=true`,
    })
    expect(screen.getByText('4 pendientes de llamada')).toBeInTheDocument()
    const aviso = screen.getByText('INC-000049 escalado a Nivel 2').closest('li')!
    expect(within(aviso).getByText(/llamar a un supervisor · hace un momento/)).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('INC-000049 escaló a Nivel 2')
  })

  it('si el servicio rechaza el escalamiento, lo avisa y no cambia el nivel', async () => {
    const user = userEvent.setup()
    servidorFalso({
      fallar: ({ method }) => (method === 'PATCH' ? json({}, 503) : null),
    })
    await renderCargado()

    await user.click(screen.getByRole('button', { name: 'Escalar INC-000049' }))

    expect(await screen.findByText(/No se pudo escalar INC-000049/)).toBeInTheDocument()
    expect(within(row('INC-000049')).getByText('Nivel 1')).toBeInTheDocument()
  })

  it('al escalar a Nivel 3 lo registra como problema en Problemas y lo vincula', async () => {
    const user = userEvent.setup()
    const { llamadas, problemas, incidentes } = servidorFalso()
    await renderCargado()

    await user.click(screen.getByRole('button', { name: 'Escalar INC-000045' }))

    await waitFor(() => expect(incidentes.get(45)?.problem_id).toBe('71'))
    expect(problemas).toEqual([
      expect.objectContaining({ origen: 'manual', titulo: expect.stringContaining('INC-000045') }),
    ])
    expect(llamadas.filter((l) => l.url.startsWith('/api/problems/'))).toEqual([
      expect.objectContaining({ method: 'POST', url: PROBLEMAS }),
      { method: 'POST', url: `${PROBLEMAS}71/incidentes/`, body: { incidente_id: '45' } },
    ])
    expect(llamadas.at(-1)).toEqual({
      method: 'PATCH',
      url: `${BASE}45/`,
      body: { problem_id: '71' },
    })
    expect(within(row('INC-000045')).getByText('Problema #71')).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent(
      'Se registró en Problemas como el problema #71',
    )
  })

  it('escalar a Nivel 2 no crea un problema', async () => {
    const user = userEvent.setup()
    const { problemas } = servidorFalso()
    await renderCargado()

    await user.click(screen.getByRole('button', { name: 'Escalar INC-000049' }))

    await waitFor(() => expect(within(row('INC-000049')).getByText('Nivel 2')).toBeInTheDocument())
    expect(problemas).toEqual([])
  })

  it('si Problemas falla, el escalamiento queda hecho y lo avisa', async () => {
    const user = userEvent.setup()
    servidorFalso({
      fallar: ({ url }) =>
        url.startsWith('/api/problems/')
          ? json({ codigo: 'permiso_denegado', detalle: 'Sin permiso en Problemas.' }, 403)
          : null,
    })
    await renderCargado()

    await user.click(screen.getByRole('button', { name: 'Escalar INC-000045' }))

    await waitFor(() => expect(within(row('INC-000045')).getByText('Nivel 3')).toBeInTheDocument())
    expect(await screen.findByRole('status')).toHaveTextContent('No se pudo registrar en Problemas')
  })

  it('no deja escalar más allá del Nivel 3', async () => {
    servidorFalso()
    await renderCargado()

    expect(within(row('INC-000046')).getByRole('button', { name: 'Nivel máx.' })).toBeDisabled()
  })

  it('al cerrar un ticket lo resuelve y cierra en el servicio y retira sus avisos', async () => {
    const user = userEvent.setup()
    const { llamadas } = servidorFalso()
    await renderCargado()

    await user.click(screen.getByRole('button', { name: 'Cerrar INC-000046' }))

    await waitFor(() => expect(within(row('INC-000046')).getByText('Cerrado')).toBeInTheDocument())
    expect(llamadas.filter((l) => l.method === 'PATCH').map((l) => l.body?.status)).toEqual([
      'resuelto',
      'cerrado',
    ])
    expect(within(row('INC-000046')).getByText('Resuelto')).toBeInTheDocument()
    expect(screen.queryByText('INC-000046 escalado a Nivel 3')).not.toBeInTheDocument()
    expect(screen.getByText('2 pendientes de llamada')).toBeInTheDocument()
    expect(within(metric('Críticos activos')).getByText('1')).toBeInTheDocument()
  })

  it('al cerrar un ticket nuevo lo asigna primero al agente de la sesión', async () => {
    const user = userEvent.setup()
    const { llamadas, incidentes } = servidorFalso()
    await renderCargado({ agenteId: 'usr-001' })

    await user.click(screen.getByRole('button', { name: 'Cerrar INC-000049' }))

    await waitFor(() => expect(incidentes.get(49)?.status).toBe('cerrado'))
    expect(llamadas.filter((l) => l.method === 'PATCH').map((l) => l.body)).toEqual([
      { status: 'asignado', assigned_to: 'usr-001' },
      { status: 'en_proceso' },
      { status: 'resuelto' },
      { status: 'cerrado' },
    ])
  })

  it('marca una llamada como realizada en el servicio', async () => {
    const user = userEvent.setup()
    const { llamadas, escalamientos } = servidorFalso()
    await renderCargado()

    await user.click(
      screen.getByRole('button', { name: 'Marcar como llamado INC-000045 (Nivel 2)' }),
    )

    const aviso = screen.getByText('INC-000045 escalado a Nivel 2').closest('li')!
    expect(await within(aviso).findByText('Llamada realizada')).toBeInTheDocument()
    expect(screen.getByText('2 pendientes de llamada')).toBeInTheDocument()
    const esc = escalamientos.find((item) => item.incident_code === 'INC-000045')!
    expect(llamadas.at(-1)).toEqual({
      method: 'POST',
      url: `${ESCALAMIENTOS}${esc.id}/mark-called/`,
      body: {},
    })
    expect(esc.called_at).not.toBeNull()
  })

  it('muestra la atención vencida y los escalamientos automáticos del SLA', async () => {
    const { incidentes, escalamientos } = servidorFalso()
    incidentes.set(49, { ...incidentes.get(49)!, response_status: 'vencida' })
    escalamientos[0].automatic = true
    await renderCargado()

    expect(within(row('INC-000049')).getByText('Atención vencida')).toBeInTheDocument()
    expect(screen.getByText(/automático por SLA vencido/)).toBeInTheDocument()
  })

  it('si el servicio rechaza la llamada, lo avisa y la deja pendiente', async () => {
    const user = userEvent.setup()
    servidorFalso({
      fallar: ({ url }) =>
        url.endsWith('/mark-called/') ? json({ codigo: 'error_interno', detalle: 'x' }, 500) : null,
    })
    await renderCargado()

    await user.click(
      screen.getByRole('button', { name: 'Marcar como llamado INC-000045 (Nivel 2)' }),
    )

    expect(await screen.findByRole('status')).toHaveTextContent(/INC-000045|x/)
    expect(screen.getByText('3 pendientes de llamada')).toBeInTheDocument()
  })

  it('filtra la tabla por estado y prioridad', async () => {
    const user = userEvent.setup()
    servidorFalso()
    await renderCargado()

    await user.selectOptions(screen.getByLabelText('Filtrar por estado'), 'cerrado')
    expect(screen.getAllByRole('row')).toHaveLength(3) // encabezado + INC-000047 + INC-000044

    await user.selectOptions(screen.getByLabelText('Filtrar por prioridad'), 'baja')
    expect(screen.getAllByRole('row')).toHaveLength(2)
    expect(row('INC-000047')).toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText('Filtrar por prioridad'), 'urgente')
    expect(screen.getByText('No hay tickets con estos filtros.')).toBeInTheDocument()
  })

  it('abre el modal con el foco en el primer campo y valida los obligatorios', async () => {
    servidorFalso()
    const { user, dialog } = await openModal()
    const idField = within(dialog).getByLabelText(/id del solicitante/i)
    expect(idField).toHaveFocus()

    await user.click(within(dialog).getByRole('button', { name: 'Crear ticket' }))

    expect(within(dialog).getByText('Escribe el ID del solicitante.')).toBeInTheDocument()
    expect(within(dialog).getByText('Escribe el nombre del solicitante.')).toBeInTheDocument()
    expect(within(dialog).getByText('Describe la falla.')).toBeInTheDocument()
    expect(idField).toHaveFocus()
  })

  it('crea el incidente en el servicio y lo agrega al inicio de la tabla', async () => {
    const { llamadas } = servidorFalso()
    const { user, dialog } = await openModal()

    await user.type(within(dialog).getByLabelText(/id del solicitante/i), 'a-1077')
    await user.type(within(dialog).getByLabelText(/nombre del solicitante/i), 'Elena Soto')
    await user.click(within(dialog).getByRole('radio', { name: 'Teléfono' }))
    await user.type(
      within(dialog).getByLabelText(/descripción breve/i),
      'El proyector del aula 3 no enciende desde la mañana.',
    )
    await user.selectOptions(within(dialog).getByLabelText('Urgencia'), 'alta')
    await user.upload(
      within(dialog).getByLabelText(/evidencia/i),
      new File(['foto'], 'proyector.png', { type: 'image/png' }),
    )
    expect(within(dialog).getByText('proyector.png')).toBeInTheDocument()
    await user.click(within(dialog).getByRole('button', { name: 'Crear ticket' }))

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(llamadas.find((l) => l.method === 'POST')).toEqual({
      method: 'POST',
      url: BASE,
      body: {
        title: 'El proyector del aula 3 no enciende desde la mañana.',
        description: 'El proyector del aula 3 no enciende desde la mañana.',
        impact: 'medio',
        urgency: 'alta',
        reported_by: 'A-1077',
        assignment_group: 'nivel-1',
      },
    })
    expect(screen.getByRole('status')).toHaveTextContent('Ticket INC-000050 creado')
    const nuevo = row('INC-000050')
    expect(within(nuevo).getByText('Elena Soto')).toBeInTheDocument()
    expect(within(nuevo).getByText('A-1077')).toBeInTheDocument()
    expect(within(nuevo).getByText('Teléfono')).toBeInTheDocument()
    expect(within(nuevo).getByText('Evidencia adjunta')).toBeInTheDocument()
    expect(within(metric('Tickets abiertos')).getByText('5')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Nuevo ticket' })).toHaveFocus()
  })

  it('si el servicio rechaza el alta, conserva el formulario y muestra el motivo', async () => {
    servidorFalso({
      fallar: ({ method }) =>
        method === 'POST' ? json({ reported_by: ['Este campo no es válido.'] }, 400) : null,
    })
    const { user, dialog } = await openModal()

    await user.type(within(dialog).getByLabelText(/id del solicitante/i), 'a-1077')
    await user.type(within(dialog).getByLabelText(/nombre del solicitante/i), 'Elena Soto')
    await user.type(
      within(dialog).getByLabelText(/descripción breve/i),
      'El proyector del aula 3 no enciende desde la mañana.',
    )
    await user.click(within(dialog).getByRole('button', { name: 'Crear ticket' }))

    expect(await within(dialog).findByRole('alert')).toHaveTextContent(
      'No se pudo registrar el incidente: Este campo no es válido.',
    )
    expect(within(dialog).getByLabelText(/nombre del solicitante/i)).toHaveValue('Elena Soto')
    expect(within(dialog).getByRole('button', { name: 'Crear ticket' })).toBeEnabled()
  })

  it('rechaza evidencia de más de 10 MB', async () => {
    servidorFalso()
    const { user, dialog } = await openModal()
    const grande = new File(['x'], 'video.png', { type: 'image/png' })
    Object.defineProperty(grande, 'size', { value: 11 * 1024 * 1024 })

    await user.upload(within(dialog).getByLabelText(/evidencia/i), grande)

    expect(
      within(dialog).getByText('El archivo pesa más de 10 MB. Elige uno más ligero.'),
    ).toBeInTheDocument()
    expect(within(dialog).queryByText('video.png')).not.toBeInTheDocument()
  })

  it('muestra el estado ITIL real, el agente asignado, el servicio afectado y el SLA', async () => {
    servidorFalso()
    await renderCargado()

    const caido = row('INC-000046')
    expect(within(caido).getByText('En proceso')).toBeInTheDocument()
    expect(within(caido).getByTitle('Asignado a usr-003')).toHaveTextContent('usr-003')
    expect(within(caido).getByText('Servicio: base-datos')).toBeInTheDocument()
    expect(within(caido).getByTitle(/^SLA: vence/)).toHaveTextContent('Vence 13:00')
    expect(within(row('INC-000045')).getByTitle(/^SLA: venció/)).toHaveTextContent('Venció 12:00')
    expect(within(row('INC-000049')).getByText('Nuevo')).toBeInTheDocument()
  })

  it('carga todas las páginas que entrega el servicio', async () => {
    const pagina = (results: Incident[], next: string | null) =>
      json({ count: 2, next, previous: null, results })
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        pagina(
          [incidente(49, { impact: 'alto', urgency: 'alta', created_at: a(11, 15) })],
          'http://testing/api/incidents/v1/incidents/?page=2',
        ),
      )
      .mockResolvedValueOnce(
        pagina([incidente(48, { impact: 'bajo', urgency: 'baja', created_at: a(11, 0) })], null),
      )
      .mockResolvedValueOnce(json({ count: 0, next: null, previous: null, results: [] }))
    render(<IncidentsPage />)

    expect(await screen.findByText('INC-000048')).toBeInTheDocument()
    expect(screen.getByText('INC-000049')).toBeInTheDocument()
    expect(spy.mock.calls.map(([url]) => String(url))).toEqual([
      BASE,
      `${BASE}?page=2`,
      ESCALAMIENTOS,
    ])
  })

  it('sin incidentes muestra un estado vacío que invita a registrar el primero', async () => {
    const user = userEvent.setup()
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      json({ count: 0, next: null, previous: null, results: [] }),
    )
    render(<IncidentsPage />)

    expect(await screen.findByText('Aún no hay incidentes registrados')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Registrar el primer incidente' }))
    expect(screen.getByRole('dialog', { name: 'Abrir ticket' })).toBeInTheDocument()
  })

  it('no deja elegir la prioridad: la calcula con la matriz impacto × urgencia', async () => {
    servidorFalso()
    const { user, dialog } = await openModal()
    const prioridad = within(dialog).getByRole('status', { name: 'Prioridad' })

    expect(within(dialog).queryByRole('combobox', { name: 'Prioridad' })).not.toBeInTheDocument()
    expect(prioridad).toHaveTextContent('P3 · Media') // impacto medio × urgencia media

    await user.selectOptions(within(dialog).getByLabelText('Impacto'), 'alto')
    await user.selectOptions(within(dialog).getByLabelText('Urgencia'), 'alta')
    expect(prioridad).toHaveTextContent('P1 · Crítica')

    await user.selectOptions(within(dialog).getByLabelText('Impacto'), 'bajo')
    expect(prioridad).toHaveTextContent('P3 · Media')
  })

  it('envía el servicio afectado al registrar y lo muestra en la tabla', async () => {
    const { llamadas } = servidorFalso()
    const { user, dialog } = await openModal()

    await user.type(within(dialog).getByLabelText(/id del solicitante/i), 'a-1077')
    await user.type(within(dialog).getByLabelText(/nombre del solicitante/i), 'Elena Soto')
    await user.type(
      within(dialog).getByLabelText(/descripción breve/i),
      'No llegan los correos externos desde la mañana.',
    )
    await user.type(within(dialog).getByLabelText(/servicio afectado/i), 'correo')
    await user.click(within(dialog).getByRole('button', { name: 'Crear ticket' }))

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(llamadas.find((l) => l.method === 'POST')?.body).toMatchObject({
      affected_service: 'correo',
    })
    expect(within(row('INC-000050')).getByText('Servicio: correo')).toBeInTheDocument()
  })

  it('teclado: abre el modal con Enter y el foco queda atrapado con Tab y Shift+Tab', async () => {
    servidorFalso()
    const user = userEvent.setup()
    await renderCargado()

    screen.getByRole('button', { name: 'Nuevo ticket' }).focus()
    await user.keyboard('{Enter}')
    const dialog = screen.getByRole('dialog', { name: 'Abrir ticket' })
    expect(dialog).toHaveAttribute('aria-modal', 'true')
    expect(within(dialog).getByLabelText(/id del solicitante/i)).toHaveFocus()

    // Desde el primer control, Shift+Tab y Tab nunca sacan el foco del diálogo.
    for (const tecla of ['{Shift>}{Tab}{/Shift}', '{Tab}', '{Tab}', '{Shift>}{Tab}{/Shift}']) {
      await user.keyboard(tecla)
      expect(dialog).toContainElement(document.activeElement as HTMLElement)
    }
    for (let i = 0; i < 25; i++) {
      await user.tab()
      expect(dialog).toContainElement(document.activeElement as HTMLElement)
    }
  })

  it('teclado: escala un incidente con Enter desde su botón', async () => {
    const { llamadas } = servidorFalso()
    const user = userEvent.setup()
    await renderCargado()

    screen.getByRole('button', { name: 'Escalar INC-000049' }).focus()
    await user.keyboard('{Enter}')

    await waitFor(() => expect(within(row('INC-000049')).getByText('Nivel 2')).toBeInTheDocument())
    expect(llamadas.filter((l) => l.method === 'PATCH').at(-1)).toMatchObject({
      method: 'PATCH',
      body: { assignment_group: 'nivel-2' },
    })
  })

  it('lector de pantalla: anuncia la carga y cuántos incidentes quedan al filtrar', async () => {
    servidorFalso()
    const user = userEvent.setup()
    render(<IncidentsPage />)
    expect(screen.getByText('Cargando incidentes…')).toHaveAttribute('role', 'status')
    await screen.findByText('INC-000049')

    const conteo = screen.getByText('Mostrando 6 de 6 incidentes')
    expect(conteo).toHaveAttribute('aria-live', 'polite')

    await user.selectOptions(screen.getByLabelText('Filtrar por estado'), 'cerrado')
    expect(conteo).toHaveTextContent('Mostrando 2 de 6 incidentes')
  })

  it('en móvil y tablet muestra tarjetas en lugar de la tabla, con las mismas acciones', async () => {
    vi.stubGlobal('matchMedia', pantalla(768))
    const { llamadas } = servidorFalso()
    const user = userEvent.setup()
    render(<IncidentsPage />)

    const lista = await screen.findByRole('list', { name: 'Incidentes' })
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
    expect(within(lista).getAllByRole('listitem')).toHaveLength(6)

    const tarjeta = within(lista).getByText('INC-000049').closest('li')!
    expect(within(tarjeta).getByText('Sin acceso al sistema escolar')).toBeInTheDocument()
    expect(within(tarjeta).getByText('Prioridad')).toBeInTheDocument()
    expect(within(tarjeta).getByText('P1 · Crítica')).toBeInTheDocument()
    expect(within(tarjeta).getByText('Nuevo')).toBeInTheDocument()

    await user.click(within(tarjeta).getByRole('button', { name: 'Escalar INC-000049' }))
    await waitFor(() => expect(within(tarjeta).getByText('Nivel 2')).toBeInTheDocument())
    expect(llamadas.filter((l) => l.method === 'PATCH').at(-1)).toMatchObject({
      method: 'PATCH',
      body: { assignment_group: 'nivel-2' },
    })
  })

  it('se cierra con Escape y devuelve el foco al botón «Nuevo ticket»', async () => {
    servidorFalso()
    const { user } = await openModal()

    await user.keyboard('{Escape}')

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Nuevo ticket' })).toHaveFocus()
  })
})
