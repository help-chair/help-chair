// Integración del módulo de Peticiones con services/requests (contracts/requests/openapi.yaml).
// El catálogo de servicios (CatalogService) sigue siendo estático: el contrato v1 no expone
// categorías ni campos adicionales. Al enviar, el id que espera el servicio se busca por nombre
// en GET /servicios/, porque cambia de una empresa a otra. Si el servicio no responde, la
// pantalla muestra el error.

import { ApiError } from '@/api/client'
import {
  aprobarPeticion,
  asignarPeticion,
  cambiarEstadoPeticion,
  crearPeticion,
  enviarEncuestaPeticion,
  listarPeticiones,
  listarServicios,
  rechazarPeticion,
  type CatalogItemContrato,
  type FiltrosPeticiones,
  type ServiceRequestContrato,
  type ServiceRequestCreateInput,
} from '@/api/requests'
import type { Rating, SurveyAnswer, SurveyInput } from '@/components/closure/options'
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

/** Deja el nombre sin acentos, mayúsculas ni espacios de más para poder compararlo. */
function normalizarNombre(nombre: string): string {
  return nombre
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/\s+/g, ' ')
    .trim()
    .toLowerCase()
}

/**
 * Busca en el catálogo del servicio (GET /servicios/) el servicio que eligió la persona.
 * Se compara por nombre porque los ids no son los mismos en todas las empresas.
 */
export function buscarServicioEnCatalogo(
  service: CatalogService,
  servicios: CatalogItemContrato[],
): CatalogItemContrato | undefined {
  const nombre = normalizarNombre(service.name)
  return servicios.find((item) => normalizarNombre(item.nombre) === nombre)
}

/**
 * Adapta una petición del contrato al modelo de la UI. El servicio se reconoce por el título:
 * las peticiones que se crean en esta pantalla llevan como título el nombre del servicio.
 */
export function peticionContratoAUI(
  p: ServiceRequestContrato,
  catalogo: CatalogService[],
): ServiceRequest {
  const titulo = normalizarNombre(p.titulo ?? '')
  const servicio =
    catalogo.find((s) => String(s.id) === String(p.servicio)) ??
    catalogo.find((s) => normalizarNombre(s.name) === titulo)

  return {
    id: p.id,
    serviceId: servicio?.id ?? String(p.servicio),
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

/** GET /api/requests/v1/peticiones/ — carga las peticiones filtradas. */
export async function cargarPeticiones(
  catalogo: CatalogService[],
  filtros: FiltrosPeticiones = {},
): Promise<ServiceRequest[]> {
  const lista = await listarPeticiones(filtros)
  if (!Array.isArray(lista)) return []
  return lista.map((p) => peticionContratoAUI(p, catalogo))
}

/** POST /api/requests/v1/peticiones/ — registra una nueva petición y la devuelve adaptada. */
export async function registrarPeticion(
  service: CatalogService,
  input: NewRequestInput,
  solicitanteId: string,
  catalogo: CatalogService[] = [service],
): Promise<ServiceRequest> {
  const servicios = await listarServicios()
  const delCatalogo = Array.isArray(servicios)
    ? buscarServicioEnCatalogo(service, servicios)
    : undefined
  if (!delCatalogo) {
    throw new ApiError(
      404,
      `«${service.name}» no está disponible en el catálogo de tu empresa. Pide a un administrador que lo active.`,
      'servicio_no_disponible',
    )
  }

  const payload: ServiceRequestCreateInput = {
    tipo: 'servicio',
    servicio: delCatalogo.id,
    titulo: service.name,
    descripcion: input.description,
    solicitante_id: solicitanteId,
  }
  const creada = await crearPeticion(payload)
  return {
    ...peticionContratoAUI(creada, catalogo),
    requester: input.requester,
    department: input.department,
    details: input.details,
    attachmentName: input.attachmentName,
  }
}

/** POST /api/requests/v1/peticiones/{id}/encuesta/ — envía la encuesta de satisfacción. */
export async function responderEncuestaPeticion(
  id: string,
  input: SurveyInput,
): Promise<SurveyAnswer> {
  const resp = await enviarEncuestaPeticion(id, input.rating, input.comment)
  return {
    rating: resp.calificacion as Rating,
    comment: resp.comentario,
    answeredAt: resp.respondida_en,
  }
}

/** POST /api/requests/v1/peticiones/{id}/cambiar-estado/ — reabre una petición resuelta. */
export async function reabrirPeticion(id: string): Promise<ServiceRequestContrato> {
  return cambiarEstadoPeticion(id, { estado: 'reabierto' })
}

/** POST /api/requests/v1/peticiones/{id}/cambiar-estado/ — cancela una petición con motivo. */
export async function cancelarPeticion(
  id: string,
  motivo: string,
): Promise<ServiceRequestContrato> {
  return cambiarEstadoPeticion(id, { estado: 'cancelado', motivo_cancelacion: motivo })
}

/** POST /api/requests/v1/peticiones/{id}/aprobar/ — aprueba una petición pendiente en cola. */
export async function aprobarEnCola(
  id: string,
  aprobadorId: string,
  catalogo: CatalogService[],
): Promise<ServiceRequest> {
  const actualizada = await aprobarPeticion(id, aprobadorId)
  return peticionContratoAUI(actualizada, catalogo)
}

/** POST /api/requests/v1/peticiones/{id}/rechazar/ — rechaza una petición pendiente con motivo. */
export async function rechazarEnCola(
  id: string,
  aprobadorId: string,
  motivo: string,
  catalogo: CatalogService[],
): Promise<ServiceRequest> {
  const actualizada = await rechazarPeticion(id, aprobadorId, motivo)
  return peticionContratoAUI(actualizada, catalogo)
}

/**
 * Avanza una petición desde la Cola de atención:
 * - Si pasa a `en_proceso` y estaba en `nuevo`/`reabierto`, primero la asigna al agente si tiene ID.
 * - Si pasa a `resuelto`, actualiza el estado para habilitar la encuesta del solicitante.
 */
export async function avanzarEstadoEnCola(
  request: ServiceRequest,
  siguienteEstado: 'en_proceso' | 'resuelto',
  agenteId: string,
  catalogo: CatalogService[],
): Promise<ServiceRequest> {
  if (
    siguienteEstado === 'en_proceso' &&
    agenteId &&
    (request.status === 'nuevo' || request.status === 'reabierto')
  ) {
    await asignarPeticion(request.id, agenteId)
  }
  const actualizada = await cambiarEstadoPeticion(request.id, { estado: siguienteEstado })
  return peticionContratoAUI(actualizada, catalogo)
}
