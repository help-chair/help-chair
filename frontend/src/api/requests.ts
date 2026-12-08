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

export interface CatalogItemContrato {
  id: number
  nombre: string
  descripcion: string
  activo: boolean
  creado_en: string
}

export interface ServiceRequestCreateInput {
  tipo?: 'servicio' | 'cambio'
  servicio: number
  titulo: string
  descripcion: string
  solicitante_id: string
  aprobador_id?: string
  evento_id?: string
}

export interface ServiceRequestPatchInput {
  asignado_a_id?: string
  titulo?: string
  descripcion?: string
}

export interface StatusChangeInput {
  estado: 'nuevo' | 'asignado' | 'en_proceso' | 'resuelto' | 'cerrado' | 'reabierto' | 'cancelado'
  motivo_cancelacion?: string
}

export interface FiltrosPeticiones {
  solicitante_id?: string
  asignado_a_id?: string
  estado?: string
  estado_aprobacion?: string
  tipo?: 'servicio' | 'cambio'
}

/** GET /api/requests/v1/peticiones/ — lista las peticiones con filtros opcionales. */
export function listarPeticiones(
  filtros: FiltrosPeticiones = {},
): Promise<ServiceRequestContrato[]> {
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

/** PATCH /api/requests/v1/peticiones/{id}/ — actualiza parcialmente una petición. */
export function actualizarPeticion(
  id: string,
  cambios: ServiceRequestPatchInput,
): Promise<ServiceRequestContrato> {
  return apiPatch<ServiceRequestContrato>(`/api/requests/v1/peticiones/${id}/`, cambios)
}

/**
 * POST /api/requests/v1/peticiones/{id}/cambiar-estado/ — transiciona el estado de una petición
 * (p. ej. `reabierto` o `cancelado` con `motivo_cancelacion`).
 */
export function cambiarEstadoPeticion(
  id: string,
  input: StatusChangeInput,
): Promise<ServiceRequestContrato> {
  return apiPost<ServiceRequestContrato>(`/api/requests/v1/peticiones/${id}/cambiar-estado/`, input)
}

/**
 * POST /api/requests/v1/peticiones/{id}/encuesta/ — registra la encuesta de satisfacción (1 a 5).
 * Si la petición estaba resuelta, el servicio la pasa a cerrada.
 */
export function enviarEncuestaPeticion(
  id: string,
  calificacion: number,
  comentario?: string,
): Promise<SatisfactionSurvey> {
  return apiPost<SatisfactionSurvey>(`/api/requests/v1/peticiones/${id}/encuesta/`, {
    calificacion,
    ...(comentario ? { comentario } : {}),
  })
}

/** GET /api/requests/v1/servicios/ — lista los servicios del catálogo del backend. */
export function listarServicios(incluirInactivos = false): Promise<CatalogItemContrato[]> {
  const qs = incluirInactivos ? '?incluir_inactivos=true' : ''
  return apiGet<CatalogItemContrato[]>(`/api/requests/v1/servicios/${qs}`)
}

/** POST /api/requests/v1/peticiones/{id}/asignar/ — asigna responsable a la petición. */
export function asignarPeticion(
  id: string,
  asignado_a_id: string,
): Promise<ServiceRequestContrato> {
  return apiPost<ServiceRequestContrato>(`/api/requests/v1/peticiones/${id}/asignar/`, {
    asignado_a_id,
  })
}

/** POST /api/requests/v1/peticiones/{id}/aprobar/ — aprueba una solicitud pendiente. */
export function aprobarPeticion(id: string, aprobador_id: string): Promise<ServiceRequestContrato> {
  return apiPost<ServiceRequestContrato>(`/api/requests/v1/peticiones/${id}/aprobar/`, {
    aprobador_id,
  })
}

/** POST /api/requests/v1/peticiones/{id}/rechazar/ — rechaza una solicitud pendiente con motivo. */
export function rechazarPeticion(
  id: string,
  aprobador_id: string,
  motivo_rechazo: string,
): Promise<ServiceRequestContrato> {
  return apiPost<ServiceRequestContrato>(`/api/requests/v1/peticiones/${id}/rechazar/`, {
    aprobador_id,
    motivo_rechazo,
  })
}
