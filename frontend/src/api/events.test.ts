import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  actualizarCeldaMatriz,
  actualizarEvento,
  actualizarServicio,
  crearServicio,
  eliminarServicio,
  listarEventos,
  listarNotificaciones,
  listarServicios,
  marcarNotificacionLeida,
  obtenerEvento,
  obtenerMatrizPrioridad,
} from './events'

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

  it('envía PATCH al actualizar un evento', async () => {
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(json({ id: 'a1b2c3d4-0000-4000-8000-000000000002' }))
    await actualizarEvento('a1b2c3d4-0000-4000-8000-000000000002', {
      assigned_to_ref: 'agente-01',
      impact: 'HIGH',
    })
    expect(spy.mock.calls[0][0]).toBe(
      '/api/events/v1/events/a1b2c3d4-0000-4000-8000-000000000002',
    )
    expect((spy.mock.calls[0][1] as RequestInit).method).toBe('PATCH')
  })

  it('lista notificaciones del agente autenticado', async () => {
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(json({ count: 0, next: null, previous: null, results: [] }))
    await listarNotificaciones()
    expect(spy.mock.calls[0][0]).toBe('/api/events/v1/events/notifications')
  })

  it('marca una notificación como leída con PATCH', async () => {
    const id = 'aaaaaaaa-0000-4000-8000-000000000001'
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(json({ id, read: true }))
    await marcarNotificacionLeida(id, true)
    expect(spy.mock.calls[0][0]).toBe(`/api/events/v1/events/notifications/${id}`)
    expect((spy.mock.calls[0][1] as RequestInit).method).toBe('PATCH')
    const body = JSON.parse((spy.mock.calls[0][1] as RequestInit).body as string)
    expect(body).toEqual({ read: true })
  })

  it('administra servicios de negocio con GET, POST, PATCH y DELETE', async () => {
    const spy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(json({ count: 0, results: [] }))
    await listarServicios({ limit: 50, offset: 0 })
    expect(spy.mock.calls[0][0]).toBe('/api/events/v1/services?limit=50&offset=0')

    spy.mockResolvedValueOnce(json({ id: 1, code: 'pagos', name: 'Pagos' }))
    await crearServicio({ code: 'pagos', name: 'Pagos', importance: 'CRITICAL' })
    expect(spy.mock.calls[1][0]).toBe('/api/events/v1/services')
    expect((spy.mock.calls[1][1] as RequestInit).method).toBe('POST')

    spy.mockResolvedValueOnce(json({ id: 1, code: 'pagos', name: 'Pagos v2' }))
    await actualizarServicio(1, { name: 'Pagos v2' })
    expect(spy.mock.calls[2][0]).toBe('/api/events/v1/services/1')
    expect((spy.mock.calls[2][1] as RequestInit).method).toBe('PATCH')

    spy.mockResolvedValueOnce(new Response(null, { status: 204 }))
    await eliminarServicio(1)
    expect(spy.mock.calls[3][0]).toBe('/api/events/v1/services/1')
    expect((spy.mock.calls[3][1] as RequestInit).method).toBe('DELETE')
  })

  it('consulta y actualiza la matriz de prioridad con PUT', async () => {
    const spy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(json({ items: [] }))
    await obtenerMatrizPrioridad()
    expect(spy.mock.calls[0][0]).toBe('/api/events/v1/priority-matrix')

    spy.mockResolvedValueOnce(json({ impact: 'HIGH', urgency: 'HIGH', priority: 'P1' }))
    await actualizarCeldaMatriz('HIGH', 'HIGH', 'P1')
    expect(spy.mock.calls[1][0]).toBe('/api/events/v1/priority-matrix/HIGH/HIGH')
    expect((spy.mock.calls[1][1] as RequestInit).method).toBe('PUT')
    expect(JSON.parse((spy.mock.calls[1][1] as RequestInit).body as string)).toEqual({
      priority: 'P1',
    })
  })
})
