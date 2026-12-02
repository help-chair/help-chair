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
})
