import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  actualizarCeldaMatriz,
  actualizarEvento,
  actualizarFuenteEvento,
  actualizarPoliticaRecurrencia,
  actualizarPoliticaSla,
  actualizarServicio,
  crearFuenteEvento,
  crearPoliticaRecurrencia,
  crearPoliticaSla,
  crearServicio,
  eliminarFuenteEvento,
  eliminarPoliticaRecurrencia,
  eliminarPoliticaSla,
  eliminarServicio,
  listarEventos,
  listarFuentesEventos,
  listarHistorialEvento,
  listarNotificaciones,
  listarPoliticasRecurrencia,
  listarPoliticasSla,
  listarServicios,
  marcarNotificacionLeida,
  obtenerEvento,
  obtenerMatrizPrioridad,
  obtenerTransicionesPermitidas,
  responderEncuestaKb,
  rotarClaveFuenteEvento,
  transicionarEvento,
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
      created_from: '2026-12-01T00:00:00Z',
      created_to: '2026-12-03T23:59:59Z',
      open: true,
      limit: 20,
      offset: 40,
    })
    expect(String(spy.mock.calls[0][0])).toBe(
      '/api/events/v1/events?state=NEW&event_type=EXCEPTION&created_from=2026-12-01T00%3A00%3A00Z&created_to=2026-12-03T23%3A59%3A59Z&open=true&limit=20&offset=40',
    )
  })

  it('consulta el detalle de un evento por ID', async () => {
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(json({ id: 'a1b2c3d4-0000-4000-8000-000000000001' }))
    await obtenerEvento('a1b2c3d4-0000-4000-8000-000000000001')
    expect(spy.mock.calls[0][0]).toBe('/api/events/v1/events/a1b2c3d4-0000-4000-8000-000000000001')
  })

  it('envía PATCH al actualizar un evento', async () => {
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(json({ id: 'a1b2c3d4-0000-4000-8000-000000000002' }))
    await actualizarEvento('a1b2c3d4-0000-4000-8000-000000000002', {
      assigned_to_ref: 'agente-01',
      impact: 'HIGH',
    })
    expect(spy.mock.calls[0][0]).toBe('/api/events/v1/events/a1b2c3d4-0000-4000-8000-000000000002')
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
    const spy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      json({
        id,
        event_id: 'a1b2c3d4-0000-4000-8000-000000000001',
        state: 'ASSIGNED',
        response_due_at: '2026-12-03T12:00:00Z',
        resolution_due_at: '2026-12-03T18:00:00Z',
        created_at: '2026-12-03T10:00:00Z',
        read_at: '2026-12-03T10:05:00Z',
      }),
    )
    await marcarNotificacionLeida(id, true)
    expect(spy.mock.calls[0][0]).toBe(`/api/events/v1/events/notifications/${id}`)
    expect((spy.mock.calls[0][1] as RequestInit).method).toBe('PATCH')
    const body = JSON.parse((spy.mock.calls[0][1] as RequestInit).body as string)
    expect(body).toEqual({ read: true })
  })

  it('consulta transiciones, aplica transición, lista historial y responde encuesta KB', async () => {
    const id = 'a1b2c3d4-0000-4000-8000-000000000009'
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(json({ state: 'ASSIGNED', allowed: ['IN_PROGRESS', 'ON_HOLD'] }))
      .mockResolvedValueOnce(json({ id, state: 'IN_PROGRESS' }))
      .mockResolvedValueOnce(json({ count: 0, next: null, previous: null, results: [] }))
      .mockResolvedValueOnce(json({ id, state: 'CLOSED', closure_code: 'KB_RESOLVED' }))

    await obtenerTransicionesPermitidas(id)
    expect(spy.mock.calls[0][0]).toBe(`/api/events/v1/events/${id}/transitions`)

    await transicionarEvento(id, { to_state: 'IN_PROGRESS', reason: 'Iniciando diagnóstico' })
    expect(spy.mock.calls[1][0]).toBe(`/api/events/v1/events/${id}/transitions`)
    expect((spy.mock.calls[1][1] as RequestInit).method).toBe('POST')
    expect(JSON.parse((spy.mock.calls[1][1] as RequestInit).body as string)).toEqual({
      to_state: 'IN_PROGRESS',
      reason: 'Iniciando diagnóstico',
    })

    await listarHistorialEvento(id, { limit: 10, offset: 0 })
    expect(spy.mock.calls[2][0]).toBe(`/api/events/v1/events/${id}/history?limit=10&offset=0`)

    await responderEncuestaKb(id, true)
    expect(spy.mock.calls[3][0]).toBe(`/api/events/v1/events/${id}/kb-survey`)
    expect((spy.mock.calls[3][1] as RequestInit).method).toBe('POST')
    expect(JSON.parse((spy.mock.calls[3][1] as RequestInit).body as string)).toEqual({
      resolved: true,
    })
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

  it('administra políticas de SLA con GET, POST, PATCH y DELETE', async () => {
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(json([]))
      .mockResolvedValueOnce(
        json({ id: 10, service_code: null, priority: 'P1', response_minutes: 15 }),
      )
      .mockResolvedValueOnce(json({ id: 10, response_minutes: 10 }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }))

    await listarPoliticasSla({ priority: 'P1', service_code: 'default' })
    expect(spy.mock.calls[0][0]).toBe(
      '/api/events/v1/sla-policies?priority=P1&service_code=default',
    )

    await crearPoliticaSla({
      service_code: null,
      priority: 'P1',
      response_minutes: 15,
      resolution_minutes: 240,
      uses_business_hours: false,
    })
    expect(spy.mock.calls[1][0]).toBe('/api/events/v1/sla-policies')
    expect((spy.mock.calls[1][1] as RequestInit).method).toBe('POST')

    await actualizarPoliticaSla(10, { response_minutes: 10 })
    expect(spy.mock.calls[2][0]).toBe('/api/events/v1/sla-policies/10')
    expect((spy.mock.calls[2][1] as RequestInit).method).toBe('PATCH')

    await eliminarPoliticaSla(10)
    expect(spy.mock.calls[3][0]).toBe('/api/events/v1/sla-policies/10')
    expect((spy.mock.calls[3][1] as RequestInit).method).toBe('DELETE')
  })

  it('administra políticas de recurrencia con GET, POST, PATCH y DELETE', async () => {
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(json([]))
      .mockResolvedValueOnce(json({ id: 20, threshold_count: 3, window_days: 7 }))
      .mockResolvedValueOnce(json({ id: 20, threshold_count: 5 }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }))

    await listarPoliticasRecurrencia()
    expect(spy.mock.calls[0][0]).toBe('/api/events/v1/recurrence-policies')

    await crearPoliticaRecurrencia({
      event_type: 'WARNING',
      category: 'FAILURE',
      service_code: 'pagos',
      threshold_count: 3,
      window_days: 7,
      action: 'CREATE_PROBLEM',
      is_active: true,
    })
    expect(spy.mock.calls[1][0]).toBe('/api/events/v1/recurrence-policies')
    expect((spy.mock.calls[1][1] as RequestInit).method).toBe('POST')

    await actualizarPoliticaRecurrencia(20, { threshold_count: 5 })
    expect(spy.mock.calls[2][0]).toBe('/api/events/v1/recurrence-policies/20')
    expect((spy.mock.calls[2][1] as RequestInit).method).toBe('PATCH')

    await eliminarPoliticaRecurrencia(20)
    expect(spy.mock.calls[3][0]).toBe('/api/events/v1/recurrence-policies/20')
    expect((spy.mock.calls[3][1] as RequestInit).method).toBe('DELETE')
  })

  it('administra fuentes de eventos y rotación de claves (v1.3)', async () => {
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(json([]))
      .mockResolvedValueOnce(
        json({ id: 30, name: 'Monitoreo', kind: 'WEBHOOK', is_active: true, api_key: 'hcev_123' }),
      )
      .mockResolvedValueOnce(json({ id: 30, name: 'Monitoreo v2', is_active: false }))
      .mockResolvedValueOnce(
        json({ id: 30, name: 'Monitoreo v2', kind: 'WEBHOOK', api_key: 'hcev_456' }),
      )
      .mockResolvedValueOnce(new Response(null, { status: 204 }))

    await listarFuentesEventos()
    expect(spy.mock.calls[0][0]).toBe('/api/events/v1/sources')

    const creada = await crearFuenteEvento({ name: 'Monitoreo', kind: 'WEBHOOK' })
    expect(creada.api_key).toBe('hcev_123')
    expect(spy.mock.calls[1][0]).toBe('/api/events/v1/sources')
    expect((spy.mock.calls[1][1] as RequestInit).method).toBe('POST')

    await actualizarFuenteEvento(30, { name: 'Monitoreo v2', is_active: false })
    expect(spy.mock.calls[2][0]).toBe('/api/events/v1/sources/30')
    expect((spy.mock.calls[2][1] as RequestInit).method).toBe('PATCH')

    const rotada = await rotarClaveFuenteEvento(30)
    expect(rotada.api_key).toBe('hcev_456')
    expect(spy.mock.calls[3][0]).toBe('/api/events/v1/sources/30/rotate-key')
    expect((spy.mock.calls[3][1] as RequestInit).method).toBe('POST')

    await eliminarFuenteEvento(30)
    expect(spy.mock.calls[4][0]).toBe('/api/events/v1/sources/30')
    expect((spy.mock.calls[4][1] as RequestInit).method).toBe('DELETE')
  })
})
