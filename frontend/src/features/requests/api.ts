// Integración del módulo de Peticiones con services/requests (contracts/requests/openapi.yaml).
// El catálogo de servicios (CatalogService) sigue siendo estático: el contrato v1 no lo expone.
// Si el servicio no responde, la pantalla muestra el error y permite reintentar.

import {
  actualizarPeticion,
  crearPeticion,
  listarPeticiones,
  type FiltrosPeticiones,
  type ServiceRequestContrato,
  type ServiceRequestCreateInput,
} from '@/api/requests'
import type { Rating } from '@/components/closure/options'
import type {
  ApprovalStatus,
  CatalogService,
  NewRequestInput,
  RequestStatus,
  ServiceRequest,
} from './types'

const ESTADOS_VALIDOS = new Set<RequestStatus>([
  'nuevo',
  'asignado',
  'en_proceso',
  'resuelto',
  'cerrado',
  'reabierto',
  'cancelado',
])

const APROBACIONES_VALIDAS = new Set<ApprovalStatus>([
  'no_requerida',
  'pendiente',
  'aprobado',
  'rechazado',
])

function normalizarEstado(estado: string): RequestStatus {
  return ESTADOS_VALIDOS.has(estado as RequestStatus) ? (estado as RequestStatus) : 'nuevo'
}

function normalizarAprobacion(estado: string): ApprovalStatus {
  return APROBACIONES_VALIDAS.has(estado as ApprovalStatus)
    ? (estado as ApprovalStatus)
    : 'no_requerida'
}

/** Adapta una petición del contrato al modelo de la UI. */
export function peticionContratoAUI(
  p: ServiceRequestContrato,
  catalogo: CatalogService[],
): ServiceRequest {
  const servicio = catalogo.find((s) => String(s.id) === String(p.servicio))
  return {
    id: p.id,
    serviceId: String(p.servicio),
    serviceName: servicio?.name ?? (p.titulo || `Servicio ${p.servicio}`),
    category: servicio?.category ?? 'software',
    requester: p.solicitante_id,
    department: '',
    description: p.descripcion,
    details: {},
    createdAt: p.creada,
    status: normalizarEstado(p.estado),
    approvalStatus: normalizarAprobacion(p.estado_aprobacion),
    ...(p.motivo_rechazo ? { rejectionReason: p.motivo_rechazo } : {}),
    ...(p.motivo_cancelacion ? { cancelReason: p.motivo_cancelacion } : {}),
    ...(p.encuesta
      ? {
          survey: {
            rating: p.encuesta.calificacion as Rating,
            comment: p.encuesta.comentario,
            answeredAt: p.encuesta.respondida_en,
          },
        }
      : {}),
  }
}

/** GET /api/requests/v1/peticiones/ — carga las peticiones del solicitante actual. */
export async function cargarPeticiones(
  catalogo: CatalogService[],
  filtros: FiltrosPeticiones = {},
): Promise<ServiceRequest[]> {
  const lista = await listarPeticiones(filtros)
  return lista.map((p) => peticionContratoAUI(p, catalogo))
}

/** POST /api/requests/v1/peticiones/ — registra una nueva petición y la devuelve adaptada. */
export async function registrarPeticion(
  service: CatalogService,
  input: NewRequestInput,
  solicitanteId: string,
): Promise<ServiceRequest> {
  const payload: ServiceRequestCreateInput = {
    tipo: 'servicio',
    servicio: Number(service.id) || 1,
    titulo: service.name,
    descripcion: input.description,
    solicitante_id: solicitanteId,
  }
  const creada = await crearPeticion(payload)
  return {
    ...peticionContratoAUI(creada, [service]),
    requester: input.requester,
    department: input.department,
    details: input.details,
    attachmentName: input.attachmentName,
  }
}

/** PATCH /api/requests/v1/peticiones/{id}/ — cancela una petición. */
export async function cancelarPeticion(
  id: string,
  motivo: string,
): Promise<ServiceRequestContrato> {
  return actualizarPeticion(id, { motivo_cancelacion: motivo })
}
