import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { RequestsPage } from './RequestsPage'
import type { CatalogItemContrato, ServiceRequestContrato } from '@/api/requests'

// --- helpers -----------------------------------------------------------

/** Catálogo del backend (GET /servicios/): sus ids no siguen el orden de la pantalla. */
const catalogoBackend: CatalogItemContrato[] = [
  { id: 2, nombre: 'Acceso a VPN corporativa', descripcion: '', activo: true, creado_en: '' },
  { id: 6, nombre: 'Periféricos', descripcion: '', activo: true, creado_en: '' },
  { id: 41, nombre: 'Acceso a servidor', descripcion: '', activo: false, creado_en: '' },
  { id: 42, nombre: 'acceso a  servidor ', descripcion: '', activo: true, creado_en: '' },
]

function json(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

const base: ServiceRequestContrato = {
  id: 'REQ-0016',
  tipo: 'servicio',
  servicio: 5, // Acceso a servidor en CATALOG
  titulo: 'Acceso a servidor',
  descripcion: 'Necesito acceso SSH',
  estado: 'nuevo',
  estado_aprobacion: 'pendiente',
  solicitante_id: 'usr-1',
  asignado_a_id: null,
  aprobada_en: null,
  motivo_rechazo: null,
  evento_id: '',
  motivo_cancelacion: null,
  creada: '2026-11-28T10:00:00Z',
  actualizada: '2026-11-28T10:00:00Z',
  cerrada_en: null,
  encuesta: null,
}

const peticionResuelta: ServiceRequestContrato = {
  ...base,
  id: 'REQ-0012',
  servicio: 2,
  titulo: 'Periféricos',
  estado: 'resuelto',
  estado_aprobacion: 'no_requerida',
}

const peticionEnProceso: ServiceRequestContrato = {
  ...base,
  id: 'REQ-0014',
  servicio: 3,
  titulo: 'Instalación de programa',
  estado: 'en_proceso',
  estado_aprobacion: 'no_requerida',
}

const peticionNuevaPendiente: ServiceRequestContrato = {
  ...base,
  id: 'REQ-0015',
  servicio: 5,
  titulo: 'Acceso a servidor',
  estado: 'nuevo',
  estado_aprobacion: 'pendiente',
}

const peticionCerradaCalificada: ServiceRequestContrato = {
  ...base,
  id: 'REQ-0011',
  servicio: 7,
  titulo: 'Cuenta de VPN',
  estado: 'cerrado',
  estado_aprobacion: 'no_requerida',
  encuesta: {
    calificacion: 5,
    comentario: 'Muy rápido',
    respondida_en: '2026-11-27T12:00:00Z',
  },
}

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

/** Simula un ancho de pantalla: `false` = menos de 1024 px (móvil o tablet). */
function stubEscritorio(esEscritorio: boolean) {
  vi.stubGlobal(
    'matchMedia',
    vi.fn((query: string) => ({
      matches: esEscritorio,
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })),
  )
}

// --- tests -------------------------------------------------------------

describe('RequestsPage', () => {
  it('muestra el catálogo con el tiempo de entrega y si requiere aprobación', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(() => Promise.resolve(json([])))
    render(<RequestsPage />)

    await screen.findByRole('heading', { name: 'Acceso a servidor' })

    const card = screen.getByRole('heading', { name: 'Acceso a servidor' }).closest('li')!
    expect(within(card).getByText(/entrega: 1 día hábil/i)).toBeInTheDocument()
    expect(within(card).getByText(/requiere aprobación/i)).toBeInTheDocument()
  })

  it('filtra el catálogo por categoría', async () => {
    const user = userEvent.setup()
    vi.spyOn(globalThis, 'fetch').mockImplementation(() => Promise.resolve(json([])))
    render(<RequestsPage />)

    await screen.findByRole('heading', { name: 'Acceso a servidor' })
    await user.click(screen.getByRole('button', { name: 'Telefonía' }))

    expect(
      screen.getByRole('heading', { name: 'Línea o extensión telefónica' }),
    ).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Acceso a servidor' })).not.toBeInTheDocument()
  })

  it('no envía el formulario si faltan campos obligatorios', async () => {
    const user = userEvent.setup()
    vi.spyOn(globalThis, 'fetch').mockImplementation(() => Promise.resolve(json([])))
    render(<RequestsPage />)

    await screen.findByRole('heading', { name: 'Acceso a servidor' })
    await user.click(screen.getByRole('button', { name: 'Solicitar Acceso a servidor' }))
    await user.click(screen.getByRole('button', { name: /enviar petición/i }))

    expect(screen.getByText('Escribe tu nombre completo.')).toBeInTheDocument()
    expect(screen.getByLabelText(/nombre completo/i)).toHaveFocus()
  })

  it('registra la petición con el id que el backend le dio al servicio elegido', async () => {
    const user = userEvent.setup()
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = String(input)
      if ((init as RequestInit)?.method === 'POST') {
        return Promise.resolve(json(base, 201))
      }
      // Los ids del backend no siguen el orden de la pantalla (ahí «Acceso a servidor» es el 5).
      if (url.includes('/servicios/')) return Promise.resolve(json(catalogoBackend))
      if (url.includes('/peticiones/')) return Promise.resolve(json([]))
      return Promise.resolve(json([], 404))
    })

    render(<RequestsPage solicitanteId="usr-1" />)
    await screen.findByRole('heading', { name: 'Acceso a servidor' })

    await user.click(screen.getByRole('button', { name: 'Solicitar Acceso a servidor' }))
    await user.type(screen.getByLabelText(/nombre completo/i), 'Daniela Ruiz')
    await user.selectOptions(screen.getByLabelText(/departamento/i), 'Sistemas')
    await user.type(screen.getByLabelText(/^servidor/i), 'srv-app-01')
    await user.selectOptions(screen.getByLabelText(/nivel de acceso/i), 'Solo lectura')
    await user.type(
      screen.getByLabelText(/descripción o justificación/i),
      'Necesito revisar los logs.',
    )
    await user.click(screen.getByRole('button', { name: /enviar petición/i }))

    const postCall = fetchSpy.mock.calls.find(
      ([, init]) => (init as RequestInit)?.method === 'POST',
    )
    expect(postCall).toBeTruthy()
    const payload = JSON.parse((postCall![1] as RequestInit).body as string) as Record<
      string,
      unknown
    >
    expect(payload.servicio).toBe(42)
    expect(payload.titulo).toBe('Acceso a servidor')
    expect(payload.solicitante_id).toBe('usr-1')
    expect(await screen.findByRole('status')).toHaveTextContent(/petición fue enviada/i)
  })

  it('no registra la petición si el servicio no está en el catálogo del backend', async () => {
    const user = userEvent.setup()
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = String(input)
      if (url.includes('/servicios/')) {
        return Promise.resolve(json(catalogoBackend.filter((s) => s.nombre !== 'Periféricos')))
      }
      return Promise.resolve(json([]))
    })

    render(<RequestsPage solicitanteId="usr-1" />)
    await screen.findByRole('heading', { name: 'Periféricos' })
    await user.click(screen.getByRole('button', { name: 'Solicitar Periféricos' }))
    await user.type(screen.getByLabelText(/nombre completo/i), 'Daniela Ruiz')
    await user.selectOptions(screen.getByLabelText(/departamento/i), 'Sistemas')
    await user.selectOptions(screen.getByLabelText(/^periférico/i), 'Monitor')
    await user.type(screen.getByLabelText(/descripción o justificación/i), 'Se dañó el mío.')
    await user.click(screen.getByRole('button', { name: /enviar petición/i }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      /«Periféricos» todavía no está dado de alta en el catálogo/,
    )
    const posts = fetchSpy.mock.calls.filter(([, init]) => (init as RequestInit)?.method === 'POST')
    expect(posts).toHaveLength(0)
  })

  it('califica una petición resuelta en el servicio y la cierra', async () => {
    const user = userEvent.setup()
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = String(input)
      if (url.includes('/encuesta/') && (init as RequestInit)?.method === 'POST') {
        return Promise.resolve(
          json({ calificacion: 5, respondida_en: '2026-11-28T12:00:00Z' }, 201),
        )
      }
      return Promise.resolve(json([peticionResuelta]))
    })
    render(<RequestsPage />)

    await user.click(screen.getByRole('button', { name: /mis peticiones/i }))
    const card = (await screen.findByText('REQ-0012')).closest('li')!
    expect(within(card).getByRole('listitem', { current: 'step' })).toHaveTextContent(/resuelta/i)

    await user.click(within(card).getByRole('radio', { name: 'Excelente' }))
    await user.click(within(card).getByRole('button', { name: 'Calificar y cerrar petición' }))

    expect(fetchSpy).toHaveBeenCalledWith(
      '/api/requests/v1/peticiones/REQ-0012/encuesta/',
      expect.objectContaining({ method: 'POST' }),
    )
    expect(within(card).queryByRole('listitem', { current: 'step' })).not.toBeInTheDocument()
    expect(within(card).getByRole('list', { name: /línea de vida/i })).toHaveTextContent(
      'Cerrada (completado)',
    )
    expect(within(card).getByRole('status')).toHaveTextContent(/gracias por tu calificación/i)
    expect(within(card).getByText(/calificaste la atención como/i)).toHaveTextContent('Excelente')
    expect(within(card).queryByRole('radio')).not.toBeInTheDocument()
  })

  it('reabre una petición que no quedó resuelta llamando a cambiar-estado', async () => {
    const user = userEvent.setup()
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = String(input)
      if (url.includes('/cambiar-estado/') && (init as RequestInit)?.method === 'POST') {
        return Promise.resolve(json({ ...peticionResuelta, estado: 'reabierto' }))
      }
      return Promise.resolve(json([peticionResuelta]))
    })
    render(<RequestsPage />)

    await user.click(screen.getByRole('button', { name: /mis peticiones/i }))
    const card = (await screen.findByText('REQ-0012')).closest('li')!
    await user.click(within(card).getByRole('button', { name: 'No quedó resuelta: reabrir' }))

    expect(fetchSpy).toHaveBeenCalledWith(
      '/api/requests/v1/peticiones/REQ-0012/cambiar-estado/',
      expect.objectContaining({ method: 'POST' }),
    )
    expect(within(card).getByText('Reabierta')).toBeInTheDocument()
    expect(within(card).queryByRole('radio')).not.toBeInTheDocument()
    expect(within(card).getByRole('button', { name: /cancelar petición/i })).toBeInTheDocument()
  })

  it('cancela una petición llamando a cambiar-estado y guarda el motivo', async () => {
    const user = userEvent.setup()
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = String(input)
      if (url.includes('/cambiar-estado/') && (init as RequestInit)?.method === 'POST') {
        return Promise.resolve(
          json({
            ...peticionEnProceso,
            estado: 'cancelado',
            motivo_cancelacion: 'Ya no la necesito',
          }),
        )
      }
      return Promise.resolve(json([peticionEnProceso]))
    })
    render(<RequestsPage />)

    await user.click(screen.getByRole('button', { name: /mis peticiones/i }))
    const card = (await screen.findByText('REQ-0014')).closest('li')!
    await user.click(within(card).getByRole('button', { name: /cancelar petición/i }))

    const dialog = screen.getByRole('dialog', { name: 'Cancelar petición' })
    await user.click(within(dialog).getByRole('radio', { name: 'Ya no la necesito' }))
    await user.click(within(dialog).getByRole('button', { name: 'Cancelar petición' }))

    expect(fetchSpy).toHaveBeenCalledWith(
      '/api/requests/v1/peticiones/REQ-0014/cambiar-estado/',
      expect.objectContaining({ method: 'POST' }),
    )
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(within(card).getByText('Cancelada')).toBeInTheDocument()
    expect(within(card).getByText('Motivo: Ya no la necesito')).toBeInTheDocument()
    expect(
      within(card).queryByRole('button', { name: /cancelar petición/i }),
    ).not.toBeInTheDocument()
  })

  it('no ofrece la encuesta en peticiones cerradas que ya se calificaron', async () => {
    const user = userEvent.setup()
    vi.spyOn(globalThis, 'fetch').mockImplementation(() =>
      Promise.resolve(json([peticionCerradaCalificada])),
    )
    render(<RequestsPage />)

    await user.click(screen.getByRole('button', { name: /mis peticiones/i }))
    const card = (await screen.findByText('REQ-0011')).closest('li')!

    expect(within(card).queryByRole('radio')).not.toBeInTheDocument()
    expect(within(card).getByText(/calificaste la atención como/i)).toHaveTextContent('Excelente')
  })

  it('no muestra la cola de atención para el usuario final', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(() => Promise.resolve(json([])))
    render(<RequestsPage />)
    await screen.findByRole('heading', { name: 'Acceso a servidor' })

    expect(screen.queryByRole('button', { name: /cola de atención/i })).not.toBeInTheDocument()
  })

  it('muestra la cola de atención para los agentes y filtra por estado', async () => {
    const user = userEvent.setup()
    vi.spyOn(globalThis, 'fetch').mockImplementation(() =>
      Promise.resolve(json([peticionNuevaPendiente, peticionEnProceso])),
    )
    render(<RequestsPage puedeGestionar />)

    await user.click(await screen.findByRole('button', { name: /cola de atención/i }))
    await screen.findByText('REQ-0015')
    await user.click(screen.getByRole('button', { name: 'Nueva' }))

    const table = screen.getByRole('table')
    expect(within(table).getByText('REQ-0015')).toBeInTheDocument()
    expect(within(table).getByText('Por aprobar')).toBeInTheDocument()
    expect(within(table).queryByText('REQ-0014')).not.toBeInTheDocument()
  })

  it('la cola es una tabla accesible en escritorio y anuncia cuántas peticiones hay', async () => {
    const user = userEvent.setup()
    stubEscritorio(true)
    vi.spyOn(globalThis, 'fetch').mockImplementation(() =>
      Promise.resolve(json([peticionNuevaPendiente, peticionEnProceso])),
    )
    render(<RequestsPage puedeGestionar />)

    await user.click(await screen.findByRole('button', { name: /cola de atención/i }))

    const table = await screen.findByRole('table', { name: 'Cola de atención de peticiones' })
    for (const header of within(table).getAllByRole('columnheader')) {
      expect(header).toHaveAttribute('scope', 'col')
    }
    expect(screen.getByText('2 peticiones')).toHaveAttribute('aria-live', 'polite')

    await user.click(screen.getByRole('button', { name: 'En proceso' }))
    expect(screen.getByText('1 petición de 2')).toBeInTheDocument()
  })

  it('en móvil y tablet la cola se muestra como tarjetas, sin tabla', async () => {
    const user = userEvent.setup()
    stubEscritorio(false)
    vi.spyOn(globalThis, 'fetch').mockImplementation(() =>
      Promise.resolve(json([peticionNuevaPendiente, peticionEnProceso])),
    )
    render(<RequestsPage puedeGestionar />)

    await user.click(await screen.findByRole('button', { name: /cola de atención/i }))

    const list = await screen.findByRole('list', { name: 'Cola de atención de peticiones' })
    expect(within(list).getAllByRole('listitem')).toHaveLength(2)
    expect(within(list).getByText('REQ-0015')).toBeInTheDocument()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })

  it('muestra un folio corto para los UUID del backend y lo usa en el botón de cancelar', async () => {
    const user = userEvent.setup()
    vi.spyOn(globalThis, 'fetch').mockImplementation(() =>
      Promise.resolve(json([{ ...peticionEnProceso, id: '3f2a9c4e-8d1b-4b5a-9e2f-1c7d6a5b4e3f' }])),
    )
    render(<RequestsPage />)

    await user.click(await screen.findByRole('button', { name: /mis peticiones/i }))

    const folio = await screen.findByText('REQ-3F2A9C4E')
    expect(folio).toHaveAttribute('title', '3f2a9c4e-8d1b-4b5a-9e2f-1c7d6a5b4e3f')
    expect(
      screen.getByRole('button', { name: 'Cancelar petición REQ-3F2A9C4E' }),
    ).toBeInTheDocument()
  })

  it('muestra el error del servicio y permite reintentar', async () => {
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockRejectedValueOnce(new Error('sin conexión'))
      .mockResolvedValueOnce(json([]))

    const user = userEvent.setup()
    render(<RequestsPage />)

    expect(await screen.findByRole('alert')).toHaveTextContent(/conexión|no se pudieron/i)

    await user.click(screen.getByRole('button', { name: /reintentar/i }))
    expect(fetchSpy).toHaveBeenCalledTimes(2)
  })

  it('aprueba, atiende y resuelve peticiones desde la Cola de atención', async () => {
    const user = userEvent.setup()
    stubEscritorio(true)
    const llamadas: { url: string; method: string; body?: unknown }[] = []
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      const body = init?.body ? JSON.parse(String(init.body)) : undefined
      llamadas.push({ url, method, body })

      if (url.endsWith('/aprobar/')) {
        return json({ ...peticionNuevaPendiente, estado_aprobacion: 'aprobado' })
      }
      if (url.endsWith('/asignar/')) {
        return json({ ...peticionNuevaPendiente, estado: 'asignado', asignado_a_id: 'ag-1' })
      }
      if (url.endsWith('/cambiar-estado/')) {
        return json({
          ...peticionEnProceso,
          id: url.includes('REQ-0015') ? 'REQ-0015' : 'REQ-0014',
          estado: (body as { estado: string }).estado,
        })
      }
      return json([peticionNuevaPendiente, peticionEnProceso])
    })

    render(<RequestsPage puedeGestionar solicitanteId="ag-1" />)
    await user.click(await screen.findByRole('button', { name: /cola de atención/i }))

    await user.click(await screen.findByRole('button', { name: 'Aprobar REQ-0015' }))
    expect(await screen.findByText(/solicitud REQ-0015 aprobada/i)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Resolver REQ-0014' }))
    expect(
      await screen.findByText(/marcada como resuelta\. El solicitante ya puede calificarla/i),
    ).toBeInTheDocument()
    expect(llamadas.some((l) => l.url.endsWith('/REQ-0015/aprobar/') && l.method === 'POST')).toBe(
      true,
    )
    expect(
      llamadas.some((l) => l.url.endsWith('/REQ-0014/cambiar-estado/') && l.method === 'POST'),
    ).toBe(true)
  })
})
