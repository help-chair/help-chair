// Integración del módulo de Eventos con services/events (contracts/events/openapi.yaml).
// Sin datos de ejemplo: si el servicio no responde, la pantalla muestra el error y permite reintentar.
import { ApiError } from '@/api/client'
import {
  listarEventos,
  obtenerEvento,
  type EventDetail,
  type EventListItem,
  type EventPage,
  type EventosFiltros,
} from '@/api/events'

export async function cargarPaginaEventos(filtros: EventosFiltros = {}): Promise<EventPage> {
  const pagina = await listarEventos(filtros)
  // Si el ingress no enruta /api/events, puede llegar otra cosa con 200: se reporta como error.
  if (!Array.isArray(pagina?.results) || typeof pagina.count !== 'number') {
    throw new ApiError(
      200,
      'El servicio de Eventos respondió en un formato inesperado.',
      'respuesta_invalida',
    )
  }
  return pagina
}

export async function cargarEventos(filtros: EventosFiltros = {}): Promise<EventListItem[]> {
  const pagina = await cargarPaginaEventos(filtros)
  return pagina.results
}

export async function cargarDetalleEvento(id: string): Promise<EventDetail> {
  const detalle = await obtenerEvento(id)
  if (!detalle?.id) {
    throw new ApiError(
      200,
      'El servicio de Eventos respondió un detalle inválido.',
      'respuesta_invalida',
    )
  }
  return detalle
}
