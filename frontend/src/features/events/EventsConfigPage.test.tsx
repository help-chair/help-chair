import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { EventsConfigPage } from './EventsConfigPage'

function json(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

const SERVICIO_BASE = {
  id: 1,
  code: 'gateway-pagos',
  name: 'Gateway de Pagos',
  description: 'Procesamiento de cobros',
  importance: 'CRITICAL',
  owner_department_ref: 'finanzas',
  is_active: true,
  created_at: '2026-11-01T00:00:00Z',
  updated_at: '2026-11-01T00:00:00Z',
}

const MATRIZ_BASE = [
  { impact: 'HIGH', urgency: 'HIGH', priority: 'P1' },
  { impact: 'HIGH', urgency: 'MEDIUM', priority: 'P2' },
  { impact: 'HIGH', urgency: 'LOW', priority: 'P3' },
  { impact: 'MEDIUM', urgency: 'HIGH', priority: 'P2' },
  { impact: 'MEDIUM', urgency: 'MEDIUM', priority: 'P3' },
  { impact: 'MEDIUM', urgency: 'LOW', priority: 'P4' },
  { impact: 'LOW', urgency: 'HIGH', priority: 'P3' },
  { impact: 'LOW', urgency: 'MEDIUM', priority: 'P4' },
  { impact: 'LOW', urgency: 'LOW', priority: 'P4' },
]

afterEach(() => vi.restoreAllMocks())

describe('EventsConfigPage', () => {
  it('carga catálogo de servicios y matriz de prioridad y permite crear servicio', async () => {
    const spy = vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url.includes('/services') && method === 'POST') {
        return Promise.resolve(
          json(
            {
              ...SERVICIO_BASE,
              id: 2,
              code: 'sso-corp',
              name: 'SSO Corporativo',
              importance: 'HIGH',
            },
            201,
          ),
        )
      }
      if (url.includes('/services')) {
        return Promise.resolve(
          json({ count: 1, next: null, previous: null, results: [SERVICIO_BASE] }),
        )
      }
      if (url.includes('/priority-matrix')) {
        return Promise.resolve(json({ items: MATRIZ_BASE }))
      }
      return Promise.resolve(json({}))
    })

    render(<EventsConfigPage />)

    await screen.findByText('Gateway de Pagos')
    expect(screen.getByText('gateway-pagos')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Nuevo servicio' }))
    fireEvent.change(screen.getByLabelText(/Código/i), { target: { value: 'sso-corp' } })
    fireEvent.change(screen.getByLabelText(/Nombre/i), { target: { value: 'SSO Corporativo' } })
    fireEvent.click(screen.getByRole('button', { name: 'Crear Servicio' }))

    await screen.findByText('SSO Corporativo')
    expect(
      spy.mock.calls.some(([u, req]) => String(u).includes('/services') && req?.method === 'POST'),
    ).toBe(true)
  })

  it('actualiza una celda de la matriz de prioridad con PUT y muestra aviso', async () => {
    const spy = vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url.includes('/services')) {
        return Promise.resolve(
          json({ count: 1, next: null, previous: null, results: [SERVICIO_BASE] }),
        )
      }
      if (url.includes('/priority-matrix/LOW/LOW') && method === 'PUT') {
        return Promise.resolve(json({ impact: 'LOW', urgency: 'LOW', priority: 'P3' }))
      }
      if (url.includes('/priority-matrix')) {
        return Promise.resolve(json({ items: MATRIZ_BASE }))
      }
      return Promise.resolve(json({}))
    })

    render(<EventsConfigPage />)
    await screen.findByText('Gateway de Pagos')

    const select = screen.getByLabelText('Prioridad para Impacto Bajo y Urgencia Bajo')
    fireEvent.change(select, { target: { value: 'P3' } })

    await waitFor(() => {
      expect(
        spy.mock.calls.some(
          ([u, req]) => String(u).includes('/priority-matrix/LOW/LOW') && req?.method === 'PUT',
        ),
      ).toBe(true)
    })
    await screen.findByText(/Prioridad actualizada a P3/i)
  })

  it('muestra el error 409 del backend si el servicio está en uso al eliminar', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url.includes('/services/1') && method === 'DELETE') {
        return Promise.resolve(
          json({ detail: 'El servicio tiene eventos o políticas asociadas.' }, 409),
        )
      }
      if (url.includes('/services')) {
        return Promise.resolve(
          json({ count: 1, next: null, previous: null, results: [SERVICIO_BASE] }),
        )
      }
      if (url.includes('/priority-matrix')) {
        return Promise.resolve(json({ items: MATRIZ_BASE }))
      }
      return Promise.resolve(json({}))
    })

    render(<EventsConfigPage />)
    await screen.findByText('Gateway de Pagos')

    fireEvent.click(screen.getByRole('button', { name: 'Eliminar servicio Gateway de Pagos' }))
    await screen.findByText('El servicio tiene eventos o políticas asociadas.')
  })

  it('muestra tarjetas de servicios en móvil/tablet (< 1024 px)', async () => {
    Object.defineProperty(window, 'matchMedia', {
      configurable: true,
      writable: true,
      value: vi.fn().mockImplementation((query: string) => ({
        matches: false,
        media: query,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      })),
    })

    vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = String(input)
      if (url.includes('/services')) {
        return Promise.resolve(
          json({ count: 1, next: null, previous: null, results: [SERVICIO_BASE] }),
        )
      }
      return Promise.resolve(json({ items: MATRIZ_BASE }))
    })

    render(<EventsConfigPage />)
    await screen.findByText('Gateway de Pagos')

    expect(
      screen.queryByRole('table', { name: 'Catálogo de servicios de negocio' }),
    ).not.toBeInTheDocument()
    expect(
      screen.getByRole('list', { name: 'Catálogo de servicios de negocio' }),
    ).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: 'Editar servicio Gateway de Pagos' }),
    ).toBeInTheDocument()

    delete (window as { matchMedia?: unknown }).matchMedia
  })

  it('administra políticas de SLA y políticas de recurrencia desde Configuración', async () => {
    const slaInicial = {
      id: 1,
      service_code: null,
      priority: 'P1',
      response_minutes: 15,
      resolution_minutes: 240,
      uses_business_hours: false,
      created_at: '2026-12-01T00:00:00Z',
      updated_at: '2026-12-01T00:00:00Z',
    }
    const recurrenciaInicial = {
      id: 1,
      event_type: 'WARNING',
      category: null,
      service_code: null,
      threshold_count: 3,
      window_days: 7,
      action: 'WATCH_ALERT',
      is_active: true,
      created_at: '2026-12-01T00:00:00Z',
      updated_at: '2026-12-01T00:00:00Z',
    }

    const spy = vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url.includes('/services')) {
        return Promise.resolve(
          json({ count: 1, next: null, previous: null, results: [SERVICIO_BASE] }),
        )
      }
      if (url.includes('/priority-matrix')) {
        return Promise.resolve(json({ items: MATRIZ_BASE }))
      }
      if (url.includes('/sla-policies') && method === 'POST') {
        return Promise.resolve(
          json(
            {
              ...slaInicial,
              id: 2,
              service_code: 'gateway-pagos',
              priority: 'P2',
              response_minutes: 30,
              resolution_minutes: 480,
            },
            201,
          ),
        )
      }
      if (url.includes('/sla-policies')) {
        return Promise.resolve(json([slaInicial]))
      }
      if (url.includes('/recurrence-policies') && method === 'POST') {
        return Promise.resolve(
          json(
            {
              ...recurrenciaInicial,
              id: 2,
              service_code: 'gateway-pagos',
              threshold_count: 5,
              window_days: 14,
              action: 'CREATE_PROBLEM',
            },
            201,
          ),
        )
      }
      if (url.includes('/recurrence-policies')) {
        return Promise.resolve(json([recurrenciaInicial]))
      }
      return Promise.resolve(json({}))
    })

    render(<EventsConfigPage />)

    await screen.findByText('15 min')
    await screen.findByText('3 veces en 7 días')

    // Crear nueva política SLA
    fireEvent.click(screen.getByRole('button', { name: 'Nueva política SLA' }))
    fireEvent.click(screen.getByRole('button', { name: 'Crear Política SLA' }))
    await screen.findByText('30 min')

    // Crear nueva política de recurrencia
    fireEvent.click(screen.getByRole('button', { name: 'Nueva política de recurrencia' }))
    fireEvent.change(screen.getByLabelText(/Umbral de ocurrencias/i), { target: { value: '5' } })
    fireEvent.change(screen.getByLabelText(/Ventana de tiempo/i), { target: { value: '14' } })
    fireEvent.change(screen.getByLabelText(/Acción al cruzar el umbral/i), {
      target: { value: 'CREATE_PROBLEM' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Crear Política de Recurrencia' }))
    await screen.findByText('5 veces en 14 días')

    expect(
      spy.mock.calls.some(([u, r]) => String(u).includes('/sla-policies') && r?.method === 'POST'),
    ).toBe(true)
    expect(
      spy.mock.calls.some(
        ([u, r]) => String(u).includes('/recurrence-policies') && r?.method === 'POST',
      ),
    ).toBe(true)
  })

  it('crea una fuente Webhook, muestra su api_key única y permite rotarla (v1.3)', async () => {
    const fuenteInicial = {
      id: 1,
      name: 'Formulario Web',
      kind: 'USER_FORM',
      is_active: true,
      created_at: '2026-12-01T00:00:00Z',
      updated_at: '2026-12-01T00:00:00Z',
    }
    const fuenteWebhook = {
      id: 2,
      name: 'Prometheus',
      kind: 'WEBHOOK',
      is_active: true,
      created_at: '2026-12-06T00:00:00Z',
      updated_at: '2026-12-06T00:00:00Z',
      api_key: 'hcev_clave_inicial_demo',
    }

    vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url.includes('/services')) {
        return Promise.resolve(
          json({ count: 1, next: null, previous: null, results: [SERVICIO_BASE] }),
        )
      }
      if (url.includes('/priority-matrix')) {
        return Promise.resolve(json({ items: MATRIZ_BASE }))
      }
      if (url.includes('/sources/2/rotate-key') && method === 'POST') {
        return Promise.resolve(json({ ...fuenteWebhook, api_key: 'hcev_clave_rotada_demo' }))
      }
      if (url.includes('/sources') && method === 'POST') {
        return Promise.resolve(json(fuenteWebhook, 201))
      }
      if (url.includes('/sources')) {
        return Promise.resolve(json([fuenteInicial]))
      }
      return Promise.resolve(json([]))
    })

    render(<EventsConfigPage />)

    await screen.findByText('Formulario Web')
    expect(
      screen.queryByRole('button', { name: 'Rotar clave de Formulario Web' }),
    ).not.toBeInTheDocument()

    // Crear nueva fuente Webhook y verificar banner con clave única
    fireEvent.click(screen.getByRole('button', { name: 'Nueva fuente' }))
    fireEvent.change(screen.getByLabelText(/Nombre de la fuente/i), {
      target: { value: 'Prometheus' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Crear Fuente' }))

    await screen.findByText('hcev_clave_inicial_demo')

    // Rotar clave de Prometheus y verificar nueva clave
    fireEvent.click(screen.getByRole('button', { name: 'Rotar clave de Prometheus' }))
    await screen.findByText('hcev_clave_rotada_demo')
  })
})
