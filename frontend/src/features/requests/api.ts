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
import type { CatalogService, NewRequestInput, ServiceRequest } from './types'

/** Mapeo de estados del contrato al modelo de la UI. */
const ESTADO_APROBACION: Record<string, 'aprobacion_pendiente' | 'enviada' | 'en_provision' | 'completada'> = {
  pendiente: 'aprobacion_pendiente',
  aprobado: 'en_provision',
  rechazado: 'completada',
  no_requerida: 'enviada',
}

function estadoParaUI(
  estado: string,
  estadoAprobacion: string,
): ServiceRequest['status'] {
  if (estado === 'cerrado' || estado === 'resuelto') return 'completada'
  if (estado === 'en_proceso' || estado === 'asignado') return 'en_provision'
  return ESTADO_APROBACION[estadoAprobacion] ?? 'enviada'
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
    serviceName: servicio?.name ?? `Servicio ${p.servicio}`,
    category: servicio?.category ?? 'software',
    requester: p.solicitante_id,
    department: '',
    description: p.descripcion,
    details: {},
    createdAt: p.creada,
    status: estadoParaUI(p.estado, p.estado_aprobacion),
    requiresApproval: p.estado_aprobacion !== 'no_requerida',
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
    servicio: Number(service.id),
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
