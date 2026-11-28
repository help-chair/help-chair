// Cliente tipado para services/requests (contracts/requests/openapi.yaml).
// Rutas relativas (/api/requests/v1/...): el proxy de Vite las reenvía en desarrollo;
// en testing y producción lo hace el ingress según el Host.

import { apiGet, apiPatch, apiPost } from './client'

/** GET /api/requests/v1/peticiones/ */
export interface ServiceRequestContrato {
  id: string
  tipo: 'servicio' | 'cambio'
  servicio: number
  titulo: string
  descripcion: string
  estado: string
  estado_aprobacion: string
  aprobador_id?: string
  aprobada_en: string | null
  motivo_rechazo: string | null
  solicitante_id: string
  asignado_a_id: string | null
  evento_id?: string
  motivo_cancelacion: string | null
  creada: string
  actualizada: string
  cerrada_en: string | null
  encuesta: SatisfactionSurvey | null
}

export interface SatisfactionSurvey {
  calificacion: number
  comentario?: string
  respondida_en: string
}

export interface ServiceRequestCreateInput {
  tipo?: 'servicio' | 'cambio'
  servicio: number
  titulo: string
  descripcion: string
  solicitante_id: string
  aprobador_id?: string
}

export interface ServiceRequestPatchInput {
  estado?: string
  motivo_cancelacion?: string
  asignado_a_id?: string
  titulo?: string
  descripcion?: string
}

export interface FiltrosPeticiones {
  solicitante_id?: string
  asignado_a_id?: string
  estado?: string
  estado_aprobacion?: string
  tipo?: 'servicio' | 'cambio'
}

/** GET /api/requests/v1/peticiones/ — lista las peticiones con filtros opcionales. */
export function listarPeticiones(filtros: FiltrosPeticiones = {}): Promise<ServiceRequestContrato[]> {
  const params = new URLSearchParams()
  if (filtros.solicitante_id) params.set('solicitante_id', filtros.solicitante_id)
  if (filtros.asignado_a_id) params.set('asignado_a_id', filtros.asignado_a_id)
  if (filtros.estado) params.set('estado', filtros.estado)
  if (filtros.estado_aprobacion) params.set('estado_aprobacion', filtros.estado_aprobacion)
  if (filtros.tipo) params.set('tipo', filtros.tipo)
  const qs = params.toString()
  return apiGet<ServiceRequestContrato[]>(`/api/requests/v1/peticiones/${qs ? `?${qs}` : ''}`)
}

/** POST /api/requests/v1/peticiones/ — registra una nueva petición de servicio. */
export function crearPeticion(input: ServiceRequestCreateInput): Promise<ServiceRequestContrato> {
  return apiPost<ServiceRequestContrato>('/api/requests/v1/peticiones/', input)
}

/** GET /api/requests/v1/peticiones/{id}/ — obtiene una petición por UUID. */
export function obtenerPeticion(id: string): Promise<ServiceRequestContrato> {
  return apiGet<ServiceRequestContrato>(`/api/requests/v1/peticiones/${id}/`)
}

/** PATCH /api/requests/v1/peticiones/{id}/ — actualiza parcialmente una petición (estado, agente, etc.). */
export function actualizarPeticion(
  id: string,
  cambios: ServiceRequestPatchInput,
): Promise<ServiceRequestContrato> {
  return apiPatch<ServiceRequestContrato>(`/api/requests/v1/peticiones/${id}/`, cambios)
}
