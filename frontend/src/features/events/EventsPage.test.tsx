import { afterEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { EventsPage } from './EventsPage'

function json(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

const EVENTO_1 = {
  id: 'a1b2c3d4-1049-4000-8000-000000000001',
  origin: 'SYSTEM',
  event_type: 'EXCEPTION',
  category: 'FAILURE',
  title: 'Timeout en Gateway de Pagos',
  priority: 'P1',
  state: 'ASSIGNED',
  service_code: 'gateway-pagos',
  destination: 'INCIDENTS',
  assigned_to_ref: 'agente-n2-01',
  occurrence_count: 3,
  last_seen_at: '2026-11-28T18:20:00Z',
  resolution_due_at: null,
  created_at: '2026-11-28T18:10:00Z',
}

const DETALLE_1 = {
  ...EVENTO_1,
  message: 'El upstream de pagos excedió 5000ms en 3 intentos consecutivos.',
  payload: { latency_ms: 5340, endpoint: '/charges' },
  source_name: 'prometheus-alertmanager',
  impact: 'HIGH',
  urgency: 'HIGH',
  action_required: true,
  fingerprint: 'f'.repeat(64),
  first_seen_at: '2026-11-28T18:10:00Z',
  reporter_ref: null,
  assigned_group_ref: 'infra-n2',
  sla_policy_id: 2,
  response_due_at: '2026-11-28T18:30:00Z',
  resolved_at: null,
  closed_at: null,
  closure_code: null,
  state_reason: null,
  updated_at: '2026-11-28T18:20:00Z',
  service: {
    id: 1,
    code: 'gateway-pagos',
    name: 'Gateway de Pagos',
    description: 'Procesamiento de cobros',
    importance: 'CRITICAL',
    owner_department_ref: 'finanzas',
    is_active: true,
    created_at: '2026-11-01T00:00:00Z',
    updated_at: '2026-11-01T00:00:00Z',
  },
  routing: [
    {
      destination: 'INCIDENTS',
      rule_code: 'RULE_7_FAILURE_EXCEPTION',
      status: 'SENT',
      remote_id: 'INC-1049',
      attempts: 1,
      last_error: null,
      sent_at: '2026-11-28T18:11:00Z',
    },
  ],
}

afterEach(() => vi.restoreAllMocks())

describe('EventsPage', () => {
  it('carga eventos paginados, aplica filtros al backend y pagina', async () => {
    const spy = vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = String(input)
      if (url.includes('offset=20')) {
        return Promise.resolve(
          json({
            count: 25,
            next: null,
            previous: 'http://test/events?limit=20&offset=0',
            results: [
              { ...EVENTO_1, id: 'b2c3d4e5-0000-4000-8000-000000000002', title: 'Evento página 2' },
            ],
          }),
        )
      }
      return Promise.resolve(
        json({
          count: 25,
          next: 'http://test/events?limit=20&offset=20',
          previous: null,
          results: [EVENTO_1],
        }),
      )
    })

    render(<EventsPage />)

    await screen.findByText('Timeout en Gateway de Pagos')
    expect(screen.getByText('Mostrando 1–1 de 25 eventos')).toBeInTheDocument()
    expect(screen.getByText('Página 1 de 2')).toBeInTheDocument()

    // Filtrar por Excepciones envía event_type=EXCEPTION al backend
    fireEvent.click(screen.getByRole('button', { name: /Excepciones/i }))
    await waitFor(() => {
      const urls = spy.mock.calls.map(([u]) => String(u))
      expect(urls.some((u) => u.includes('event_type=EXCEPTION'))).toBe(true)
    })

    // Filtrar por estado y categoría
    fireEvent.change(screen.getByLabelText('Filtrar por estado'), { target: { value: 'ASSIGNED' } })
    fireEvent.change(screen.getByLabelText('Filtrar por categoría'), {
      target: { value: 'FAILURE' },
    })
    await waitFor(() => {
      const urls = spy.mock.calls.map(([u]) => String(u))
      expect(urls.some((u) => u.includes('state=ASSIGNED') && u.includes('category=FAILURE'))).toBe(
        true,
      )
    })

    // Avanzar a la página siguiente
    fireEvent.click(screen.getByRole('button', { name: /Siguiente/i }))
    await screen.findByText('Evento página 2')
    expect(screen.getByText('Página 2 de 2')).toBeInTheDocument()
  })

  it('abre el modal de detalle consumiendo GET /events/{id}', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = String(input)
      if (url.endsWith(`/events/${EVENTO_1.id}`)) {
        return Promise.resolve(json(DETALLE_1))
      }
      return Promise.resolve(json({ count: 1, next: null, previous: null, results: [EVENTO_1] }))
    })

    render(<EventsPage />)
    await screen.findByText('Timeout en Gateway de Pagos')

    fireEvent.click(screen.getByRole('button', { name: `Ver detalle de ${EVENTO_1.title}` }))

    await screen.findByText(DETALLE_1.message)
    expect(screen.getByText('RULE_7_FAILURE_EXCEPTION')).toBeInTheDocument()
    expect(screen.getByText('INC-1049')).toBeInTheDocument()
    expect(screen.getByText(/Gateway de Pagos \(gateway-pagos · Crítica\)/)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Cerrar detalle' }))
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    })
  })

  it('cumple accesibilidad por teclado, aria-pressed y trampa de foco en el modal', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = String(input)
      if (url.endsWith(`/events/${EVENTO_1.id}`)) {
        return Promise.resolve(json(DETALLE_1))
      }
      return Promise.resolve(json({ count: 1, next: null, previous: null, results: [EVENTO_1] }))
    })

    render(<EventsPage />)
    await screen.findByText('Timeout en Gateway de Pagos')

    const btnTodos = screen.getByRole('button', { name: /Todos los Eventos/i })
    const btnExcepciones = screen.getByRole('button', { name: /Excepciones/i })
    expect(btnTodos).toHaveAttribute('aria-pressed', 'true')
    expect(btnExcepciones).toHaveAttribute('aria-pressed', 'false')

    const trigger = screen.getByRole('button', { name: `Ver detalle de ${EVENTO_1.title}` })
    trigger.focus()
    fireEvent.click(trigger)

    const dialog = await screen.findByRole('dialog')
    expect(dialog).toHaveAttribute('aria-modal', 'true')
    await screen.findByText(DETALLE_1.message)

    // Tab dentro del modal cicla entre el botón cerrar superior e inferior
    const btnCerrarSup = screen.getByRole('button', { name: 'Cerrar detalle' })
    const btnCerrarInf = screen.getByRole('button', { name: 'Cerrar' })
    btnCerrarInf.focus()
    fireEvent.keyDown(window, { key: 'Tab' })
    expect(document.activeElement).toBe(btnCerrarSup)

    // Escape cierra el modal y restaura el foco al botón que lo abrió
    fireEvent.keyDown(window, { key: 'Escape' })
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    })
    expect(document.activeElement).toBe(trigger)
  })

  it('muestra error y permite reintentar cuando falla el servicio', async () => {
    let fallo = true
    vi.spyOn(globalThis, 'fetch').mockImplementation(() => {
      if (fallo) {
        return Promise.resolve(json({ detail: 'Eventos temporalmente fuera de servicio' }, 503))
      }
      return Promise.resolve(json({ count: 1, next: null, previous: null, results: [EVENTO_1] }))
    })

    render(<EventsPage />)
    await screen.findByText('No se pudieron cargar los eventos.')
    expect(screen.getByText('Eventos temporalmente fuera de servicio')).toBeInTheDocument()

    fallo = false
    fireEvent.click(screen.getByRole('button', { name: 'Reintentar' }))
    await screen.findByText('Timeout en Gateway de Pagos')
  })

  it('muestra tarjetas en móvil/tablet (< 1024 px) en lugar de la tabla', async () => {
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

    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      json({ count: 1, next: null, previous: null, results: [EVENTO_1] }),
    )

    render(<EventsPage />)
    await screen.findByText('Timeout en Gateway de Pagos')

    expect(screen.queryByRole('table')).not.toBeInTheDocument()
    expect(screen.getByRole('list', { name: 'Lista de eventos operacionales' })).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: `Ver detalle de ${EVENTO_1.title}` }),
    ).toBeInTheDocument()

    delete (window as { matchMedia?: unknown }).matchMedia
  })

  it('permite triage, transición de estado, historial y respuesta KB en el modal cuando tiene permiso', async () => {
    const detalleConKb = {
      ...DETALLE_1,
      reporter_ref: 'usuario-01',
      kb_response: {
        status: 'AWAITING_FEEDBACK',
        responded_at: '2026-11-28T18:11:00Z',
        solution: {
          article_ref: 'kb-art-1',
          title: 'Reiniciar gateway de pagos',
          content: '1. Verifica conectividad.\n2. Reinicia el servicio.',
          author_ref: 'autor-01',
        },
        survey: {
          question: '¿Te sirvió esta solución?',
          expires_at: '2026-11-30T18:11:00Z',
          answered_at: null,
          resolved: null,
        },
        usage_registered: true,
      },
    }

    const spy = vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url.endsWith(`/events/${EVENTO_1.id}`) && method === 'GET') {
        return Promise.resolve(json(detalleConKb))
      }
      if (url.endsWith(`/events/${EVENTO_1.id}`) && method === 'PATCH') {
        return Promise.resolve(json({ ...detalleConKb, assigned_to_ref: 'agente-n2-99' }))
      }
      if (url.includes(`/events/${EVENTO_1.id}/history`)) {
        return Promise.resolve(
          json({
            count: 1,
            next: null,
            previous: null,
            results: [
              {
                id: 1,
                changed_at: '2026-11-28T18:12:00Z',
                change_type: 'STATE_CHANGE',
                actor_type: 'USER',
                actor_ref: 'agente-n2-01',
                from_state: 'NEW',
                to_state: 'ASSIGNED',
                description: 'Asignado en triage inicial',
              },
            ],
          }),
        )
      }
      if (url.endsWith(`/events/${EVENTO_1.id}/transitions`) && method === 'GET') {
        return Promise.resolve(json({ state: 'ASSIGNED', allowed: ['IN_PROGRESS', 'CLOSED'] }))
      }
      if (url.endsWith(`/events/${EVENTO_1.id}/transitions`) && method === 'POST') {
        return Promise.resolve(json({ ...detalleConKb, state: 'IN_PROGRESS' }))
      }
      if (url.endsWith(`/events/${EVENTO_1.id}/kb-survey`) && method === 'POST') {
        return Promise.resolve(
          json({
            ...detalleConKb,
            state: 'CLOSED',
            closure_code: 'KB_RESOLVED',
            kb_response: { ...detalleConKb.kb_response, status: 'RESOLVED' },
          }),
        )
      }
      return Promise.resolve(json({ count: 1, next: null, previous: null, results: [EVENTO_1] }))
    })

    render(<EventsPage puedeGestionar usuarioId="usuario-01" />)
    await screen.findByText('Timeout en Gateway de Pagos')

    fireEvent.click(screen.getByRole('button', { name: `Ver detalle de ${EVENTO_1.title}` }))

    await screen.findByText('Reiniciar gateway de pagos')
    await screen.findByText('Asignado en triage inicial')

    // Triage (PATCH /events/{id})
    fireEvent.change(screen.getByLabelText('Responsable (ID / sub)'), {
      target: { value: 'agente-n2-99' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Guardar triage' }))
    await screen.findByText('Cambios de triage guardados correctamente.')

    // Transición (POST /events/{id}/transitions)
    fireEvent.change(screen.getByLabelText('Motivo de transición'), {
      target: { value: 'Iniciando atención' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Aplicar transición' }))
    await screen.findByText('Estado actualizado a En proceso.')

    // Encuesta KB (POST /events/{id}/kb-survey)
    fireEvent.click(screen.getByRole('button', { name: 'Me sirvió' }))
    await screen.findByText('Gracias por confirmar. El evento se cerró como resuelto por la KB.')

    const patchCall = spy.mock.calls.find(
      ([u, i]) => String(u).endsWith(`/events/${EVENTO_1.id}`) && i?.method === 'PATCH',
    )
    expect(patchCall).toBeDefined()
  })

  it('escala un evento hacia Incidencias vinculando source_event_id y navega al ticket', async () => {
    const onOpenIncident = vi.fn()
    let cuerpoIncidente: Record<string, unknown> | null = null

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url === '/api/incidents/v1/incidents/' && method === 'POST') {
        cuerpoIncidente = JSON.parse(String(init?.body)) as Record<string, unknown>
        return json({
          id: 77,
          code: 'INC-000077',
          title: DETALLE_1.title,
          description: DETALLE_1.message,
          impact: 'alto',
          urgency: 'alta',
          priority: 'P1',
          status: 'nuevo',
          reported_by: 'usuario-01',
          source_event_id: EVENTO_1.id,
          created_at: '2026-11-28T18:15:00Z',
          updated_at: '2026-11-28T18:15:00Z',
        })
      }
      if (url.endsWith(`/events/${EVENTO_1.id}`) && method === 'GET') {
        return json(DETALLE_1)
      }
      if (url.endsWith(`/events/${EVENTO_1.id}`) && method === 'PATCH') {
        return json(DETALLE_1)
      }
      if (url.includes(`/events/${EVENTO_1.id}/history`)) {
        return json({ count: 0, next: null, previous: null, results: [] })
      }
      if (url.endsWith(`/events/${EVENTO_1.id}/transitions`) && method === 'GET') {
        return json({ state: 'NEW', allowed: ['ASSIGNED'] })
      }
      if (url.endsWith(`/events/${EVENTO_1.id}/transitions`) && method === 'POST') {
        return json({ ...DETALLE_1, state: 'ASSIGNED' })
      }
      return json({ count: 1, next: null, previous: null, results: [EVENTO_1] })
    })

    render(<EventsPage puedeGestionar usuarioId="usuario-01" onOpenIncident={onOpenIncident} />)
    await screen.findByText('Timeout en Gateway de Pagos')
    fireEvent.click(screen.getByRole('button', { name: `Ver detalle de ${EVENTO_1.title}` }))

    fireEvent.click(await screen.findByRole('button', { name: /escalar a incidencia/i }))
    expect(
      await screen.findByText(/evento escalado como incidencia INC-000077/i),
    ).toBeInTheDocument()
    expect(cuerpoIncidente).toMatchObject({ source_event_id: EVENTO_1.id })

    fireEvent.click(screen.getByRole('button', { name: /abrir INC-000077/i }))
    expect(onOpenIncident).toHaveBeenCalledWith('INC-000077')
  })
})
