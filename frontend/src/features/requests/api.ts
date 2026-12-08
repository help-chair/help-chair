// Integración del módulo de Peticiones con services/requests (contracts/requests/openapi.yaml).
// El catálogo de la pantalla (CatalogService) sigue siendo estático porque el contrato v1 no
// expone categorías ni campos adicionales; el id que se guarda se busca por nombre en el
// catálogo del backend (GET /servicios/). Si el servicio no responde, la pantalla muestra el error.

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
import { ApiError } from '@/api/client'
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

/** Compara nombres sin distinguir mayúsculas, acentos ni espacios de más. */
function mismoNombre(a: string, b: string): boolean {
  const normalizar = (texto: string) =>
    texto
      .normalize('NFD')
      .replace(/\p{Diacritic}/gu, '')
      .trim()
      .replace(/\s+/g, ' ')
      .toLowerCase()
  return normalizar(a) === normalizar(b)
}

/**
 * Busca en el catálogo del backend el servicio que el usuario eligió en pantalla.
 * Se busca por nombre: los ids del backend dependen del orden en que se dieron de alta
 * y no coinciden con la posición del servicio en el catálogo de la pantalla.
 */
export function servicioDelBackend(
  service: CatalogService,
  servicios: CatalogItemContrato[],
): CatalogItemContrato | undefined {
  return servicios.find((item) => item.activo && mismoNombre(item.nombre, service.name))
}

/** Adapta una petición del contrato al modelo de la UI. */
export function peticionContratoAUI(
  p: ServiceRequestContrato,
  catalogo: CatalogService[],
): ServiceRequest {
  // Las peticiones que se registran desde la pantalla guardan el nombre del servicio como título.
  const servicio =
    catalogo.find((s) => String(s.id) === String(p.servicio)) ??
    catalogo.find((s) => mismoNombre(s.name, p.titulo ?? ''))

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
  const delBackend = servicioDelBackend(service, await listarServicios())
  if (!delBackend) {
    // ApiError para que la pantalla muestre este mensaje y no uno genérico.
    throw new ApiError(
      404,
      `El servicio «${service.name}» todavía no está dado de alta en el catálogo. ` +
        'Avisa a un administrador para que lo agregue.',
      'servicio_no_en_catalogo',
    )
  }
  const payload: ServiceRequestCreateInput = {
    tipo: 'servicio',
    servicio: delBackend.id,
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
