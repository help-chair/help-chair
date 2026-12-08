import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { DashboardPage } from './DashboardPage'

function json(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

afterEach(() => {
  vi.restoreAllMocks()
})

describe('DashboardPage (KPIs reales)', () => {
  it('refleja conteos reales de Eventos, Incidencias, Peticiones y Problemas', async () => {
    const ahoraIso = new Date().toISOString()
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input)
      if (url.startsWith('/api/events/v1/events')) {
        return json({
          count: 5,
          next: null,
          previous: null,
          results: [
            {
              id: 'evt-1',
              title: 'Caída de nodo principal',
              event_type: 'EXCEPTION',
              category: 'INFRASTRUCTURE',
              state: 'ACKNOWLEDGED',
              origin: 'SYSTEM',
              priority: 'P1',
              service_code: 'core-db',
              destination: 'INCIDENTS',
              occurrence_count: 2,
              first_seen_at: ahoraIso,
              last_seen_at: ahoraIso,
            },
          ],
        })
      }
      if (url.startsWith('/api/incidents/v1/incidents/')) {
        return json({
          count: 2,
          next: null,
          previous: null,
          results: [
            {
              id: 1,
              code: 'INC-000001',
              title: 'Base de datos lenta',
              description: 'Latencia alta',
              impact: 'alto',
              urgency: 'alta',
              priority: 'P1',
              status: 'en_proceso',
              support_level: 2,
              affected_service: 'core-db',
              reported_by: 'usr-1',
              sla_status: 'en_tiempo',
              created_at: ahoraIso,
              updated_at: ahoraIso,
            },
            {
              id: 2,
              code: 'INC-000002',
              title: 'Cerrado previo',
              description: 'Listo',
              impact: 'bajo',
              urgency: 'baja',
              priority: 'P4',
              status: 'cerrado',
              support_level: 1,
              reported_by: 'usr-2',
              sla_status: 'cumplido',
              created_at: ahoraIso,
              updated_at: ahoraIso,
            },
          ],
        })
      }
      if (url.startsWith('/api/requests/v1/peticiones/')) {
        return json([
          {
            id: 'req-1',
            tipo: 'cambio',
            servicio: 5,
            titulo: 'Acceso SSH',
            descripcion: 'Producción',
            estado: 'nuevo',
            estado_aprobacion: 'pendiente',
            aprobada_en: null,
            motivo_rechazo: null,
            solicitante_id: 'usr-3',
            asignado_a_id: null,
            motivo_cancelacion: null,
            creada: ahoraIso,
            actualizada: ahoraIso,
            cerrada_en: null,
            encuesta: null,
          },
        ])
      }
      if (url.startsWith('/api/problems/v1/problemas/')) {
        return json({
          count: 1,
          next: null,
          previous: null,
          results: [
            {
              id: 10,
              titulo: 'Saturación de conexiones',
              descripcion: 'Pool agotado',
              estado: 'en_analisis',
              prioridad: 'alta',
              origen: 'evento',
              causa_raiz: '',
              asignado_a_id: 'usr-n2',
              creado_en: ahoraIso,
              actualizado_en: ahoraIso,
              resuelto_en: null,
            },
          ],
        })
      }
      return json({ count: 0, next: null, previous: null, results: [] })
    })

    render(
      <DashboardPage
        onNavigate={vi.fn()}
        secciones={['dashboard', 'events', 'incidents', 'requests', 'problems', 'knowledge']}
        rolId="agente_n2"
      />,
    )

    expect(await screen.findByText('5')).toBeInTheDocument()
    expect(await screen.findByText('1 P1 Crítica activa')).toBeInTheDocument()
    expect(screen.getByText('1 en aprobación')).toBeInTheDocument()
    expect(screen.getByText('1 Activo')).toBeInTheDocument()
    expect(screen.getByText('1 En Análisis')).toBeInTheDocument()
    expect(screen.getByText('core-db')).toBeInTheDocument()
  })

  it('muestra artículos publicados reales al usuario final y permite abrirlos', async () => {
    const onOpenArticle = vi.fn()
    const user = userEvent.setup()
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input)
      if (url.startsWith('/api/knowledge/v1/articulos/')) {
        return json({
          count: 1,
          next: null,
          previous: null,
          results: [
            {
              id: '10900000-0000-4000-8000-000000000002',
              titulo: 'Conectarte a la VPN desde casa',
              contenido: 'Pasos para configurar VPN.\n1. Abrir cliente.',
              categoria: 'red',
              estado: 'publicado',
              visibilidad: 'empresa',
              autor_id: 'usr-1',
              creado_en: '2026-11-21T12:00:00Z',
              actualizado_en: '2026-11-21T12:00:00Z',
              publicado_en: '2026-11-21T12:00:00Z',
              archivado_en: null,
            },
          ],
        })
      }
      if (url.startsWith('/api/requests/v1/peticiones/')) return json([])
      return json({ count: 0, next: null, previous: null, results: [] })
    })

    render(
      <DashboardPage
        onNavigate={vi.fn()}
        secciones={['dashboard', 'requests', 'knowledge']}
        rolId="usuario_final"
        usuarioId="usr-final"
        onOpenArticle={onOpenArticle}
      />,
    )

    expect(await screen.findByText('1 Guía')).toBeInTheDocument()
    const botonArticulo = await screen.findByRole('button', {
      name: /conectarte a la vpn desde casa/i,
    })
    await user.click(botonArticulo)
    expect(onOpenArticle).toHaveBeenCalledWith('10900000-0000-4000-8000-000000000002')
  })
})
