import { afterEach, describe, expect, it, vi } from 'vitest'
import { listarEventos, obtenerEvento } from './events'

function json(data: unknown) {
  return new Response(JSON.stringify(data), {
    status: 200,
    headers: { 'Content-Type': 'application/json' },
  })
}

const VACIO = { count: 0, next: null, previous: null, results: [] }

afterEach(() => vi.restoreAllMocks())

describe('api events', () => {
  it('lista eventos con la ruta del contrato', async () => {
    const spy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(json(VACIO))
    await listarEventos()
    expect(spy.mock.calls[0][0]).toBe('/api/events/v1/events')
  })

  it('pasa los filtros y paginación como query', async () => {
    const spy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(json(VACIO))
    await listarEventos({
      state: 'NEW',
      event_type: 'EXCEPTION',
      open: true,
      limit: 20,
      offset: 40,
    })
    expect(String(spy.mock.calls[0][0])).toBe(
      '/api/events/v1/events?state=NEW&event_type=EXCEPTION&open=true&limit=20&offset=40',
    )
  })

  it('consulta el detalle de un evento por ID', async () => {
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(json({ id: 'a1b2c3d4-0000-4000-8000-000000000001' }))
    await obtenerEvento('a1b2c3d4-0000-4000-8000-000000000001')
    expect(spy.mock.calls[0][0]).toBe(
      '/api/events/v1/events/a1b2c3d4-0000-4000-8000-000000000001',
    )
  })
})
