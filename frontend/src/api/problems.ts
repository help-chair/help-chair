// API de Problemas. Contrato: contracts/problems/openapi.yaml (Equipo 5).
// Las rutas completas son `/api/problems/v1/problemas/` y `/api/problems/v1/errores-conocidos/`.
import { apiDelete, apiGet, apiPatch, apiPost } from './client'
import type {
  CambioEstado,
  ErrorConocido,
  ErrorConocidoCrear,
  Problema,
  ProblemaCrear,
  ProblemaActualizar,
  ProblemaIncidente,
} from '@/features/problems/types'

const BASE = '/api/problems/v1'

/** Envoltura de las listas paginadas del contrato. */
export interface Paginado<T> {
  count: number
  next: string | null
  previous: string | null
  results: T[]
}

/** Paginación del contrato: `page` empieza en 1 y `page_size` va de 1 a 100 (20 por omisión). */
export interface Paginacion {
  pagina?: number
  tamanoPagina?: number
}

function ponerPaginacion(query: URLSearchParams, { pagina, tamanoPagina }: Paginacion) {
  if (pagina) query.set('page', String(pagina))
  if (tamanoPagina) query.set('page_size', String(tamanoPagina))
}

export function listarProblemas(
  filtros: { estado?: string; prioridad?: string; origen?: string } & Paginacion = {},
) {
  const query = new URLSearchParams()
  if (filtros.estado) query.set('estado', filtros.estado)
  if (filtros.prioridad) query.set('prioridad', filtros.prioridad)
  if (filtros.origen) query.set('origen', filtros.origen)
  ponerPaginacion(query, filtros)
  const sufijo = query.toString()
  return apiGet<Paginado<Problema>>(`${BASE}/problemas/${sufijo ? `?${sufijo}` : ''}`)
}

export function listarErroresConocidos(
  filtros: { activo?: boolean; q?: string } & Paginacion = {},
) {
  const query = new URLSearchParams()
  if (filtros.activo !== undefined) query.set('activo', String(filtros.activo))
  if (filtros.q) query.set('q', filtros.q)
  ponerPaginacion(query, filtros)
  const sufijo = query.toString()
  return apiGet<Paginado<ErrorConocido>>(`${BASE}/errores-conocidos/${sufijo ? `?${sufijo}` : ''}`)
}

export function crearProblema(entrada: ProblemaCrear) {
  return apiPost<Problema>(`${BASE}/problemas/`, entrada)
}

export function actualizarProblema(id: number, cambios: ProblemaActualizar) {
  return apiPatch<Problema>(`${BASE}/problemas/${id}/`, cambios)
}

export function cambiarEstadoProblema(id: number, cambio: CambioEstado) {
  return apiPost<Problema>(`${BASE}/problemas/${id}/estado/`, cambio)
}

export function listarIncidentesDeProblema(id: number) {
  return apiGet<ProblemaIncidente[]>(`${BASE}/problemas/${id}/incidentes/`)
}

export function vincularIncidenteProblema(id: number, incidenteId: string) {
  return apiPost<ProblemaIncidente>(`${BASE}/problemas/${id}/incidentes/`, {
    incidente_id: incidenteId,
  })
}

export function desvincularIncidenteProblema(id: number, incidenteId: string) {
  return apiDelete(`${BASE}/problemas/${id}/incidentes/${encodeURIComponent(incidenteId)}/`)
}

export function crearErrorConocido(entrada: ErrorConocidoCrear) {
  return apiPost<ErrorConocido>(`${BASE}/errores-conocidos/`, entrada)
}
