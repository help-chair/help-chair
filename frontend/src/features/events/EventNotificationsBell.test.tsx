import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { EventNotificationsBell } from './EventNotificationsBell'

function json(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

const NOTIFICACION_1 = {
  id: '11111111-0000-4000-8000-000000000001',
  event_id: 'a1b2c3d4-0000-4000-8000-000000000001',
  state: 'ASSIGNED',
  response_due_at: '2026-12-03T12:00:00Z',
  resolution_due_at: '2026-12-03T18:00:00Z',
  created_at: '2026-12-03T10:00:00Z',
  read_at: null,
}

afterEach(() => vi.restoreAllMocks())

describe('EventNotificationsBell', () => {
  it('muestra el contador de no leídas, abre el panel y permite marcar como leída', async () => {
    const spy = vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = String(input)
      if (url.endsWith(`/events/notifications/${NOTIFICACION_1.id}`) && init?.method === 'PATCH') {
        return Promise.resolve(json({ ...NOTIFICACION_1, read_at: '2026-12-03T10:05:00Z' }))
      }
      return Promise.resolve(
        json({ count: 1, next: null, previous: null, results: [NOTIFICACION_1] }),
      )
    })

    const onIrAEventos = vi.fn()
    render(<EventNotificationsBell onIrAEventos={onIrAEventos} />)

    const boton = await screen.findByRole('button', { name: 'Notificaciones (1 sin leer)' })
    fireEvent.click(boton)

    await screen.findByRole('dialog', { name: 'Notificaciones de Eventos' })
    expect(screen.getByText('1 sin leer')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Marcar como leída' }))
    await screen.findByText('Sin notificaciones pendientes')

    fireEvent.click(screen.getByRole('button', { name: 'Ir a Gestión de Eventos' }))
    expect(onIrAEventos).toHaveBeenCalledTimes(1)

    await waitFor(() => {
      expect(spy.mock.calls.some(([, i]) => i?.method === 'PATCH')).toBe(true)
    })
  })
})
