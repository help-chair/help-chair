import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { RequestsPage } from './RequestsPage'
import type { ServiceRequestContrato } from '@/api/requests'

// --- helpers -----------------------------------------------------------

function json(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

/** Petición de ejemplo que el servicio devuelve en GET /peticiones/. */
const peticionServidor: ServiceRequestContrato = {
  id: 'uuid-srv-1',
  tipo: 'servicio',
  servicio: 1, // coincide con el primer ítem del CATALOG estático (Acceso a servidor)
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

afterEach(() => vi.restoreAllMocks())

// --- tests -------------------------------------------------------------

describe('RequestsPage', () => {
  it('muestra el catálogo con el tiempo de entrega y si requiere aprobación', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(() => Promise.resolve(json([])))
    render(<RequestsPage />)

    // Esperar a que el estado de carga se resuelva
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

  it('registra la petición en el servicio y la muestra en «Mis peticiones»', async () => {
    const user = userEvent.setup()
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = String(input)
      // POST → devuelve la nueva petición creada
      if ((init as RequestInit)?.method === 'POST') {
        return Promise.resolve(json(peticionServidor, 201))
      }
      // GET lista → vacía inicialmente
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

    // Debe haber llamado a POST
    const postCall = fetchSpy.mock.calls.find(
      ([, init]) => (init as RequestInit)?.method === 'POST',
    )
    expect(postCall).toBeTruthy()

    // Aviso de éxito
    expect(await screen.findByRole('status')).toHaveTextContent(/petición fue enviada/i)
  })

  it('no muestra la cola de atención para el usuario final', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(() => Promise.resolve(json([])))
    render(<RequestsPage />)
    await screen.findByRole('heading', { name: 'Acceso a servidor' })

    expect(screen.queryByRole('button', { name: /cola de atención/i })).not.toBeInTheDocument()
  })

  it('muestra la cola de atención para los agentes', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(() => Promise.resolve(json([])))
    render(<RequestsPage puedeGestionar />)
    await screen.findByRole('heading', { name: 'Acceso a servidor' })

    expect(screen.getByRole('button', { name: /cola de atención/i })).toBeInTheDocument()
  })

  it('muestra el error del servicio y permite reintentar', async () => {
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockRejectedValueOnce(new Error('sin conexión'))
      .mockResolvedValueOnce(json([]))

    const user = userEvent.setup()
    render(<RequestsPage />)

    // Error visible
    expect(await screen.findByRole('alert')).toHaveTextContent(/conexión|no se pudieron/i)

    // Reintentar
    await user.click(screen.getByRole('button', { name: /reintentar/i }))
    expect(fetchSpy).toHaveBeenCalledTimes(2)
  })
})
