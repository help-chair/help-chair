// Hook de estado para el módulo de Peticiones.
// Carga y persiste en services/requests; si el servicio no responde, muestra error con reintentar.

import { useCallback, useEffect, useState } from 'react'
import { mensajeDeError } from '@/api/client'
import type { SurveyInput } from '@/components/closure/options'
import {
  aprobarEnCola,
  avanzarEstadoEnCola,
  cancelarPeticion,
  cargarPeticiones,
  reabrirPeticion,
  rechazarEnCola,
  registrarPeticion,
  responderEncuestaPeticion,
} from './api'
import type { CatalogService, NewRequestInput, ServiceRequest } from './types'

export type EstadoCarga = 'cargando' | 'lista' | 'error'

export function useRequests(
  catalogo: CatalogService[],
  solicitanteId: string,
  puedeGestionar = false,
  cargar: typeof cargarPeticiones = cargarPeticiones,
) {
  const [carga, setCarga] = useState<EstadoCarga>('cargando')
  const [errorCarga, setErrorCarga] = useState('')
  const [requests, setRequests] = useState<ServiceRequest[]>([])

  const recargar = useCallback(() => {
    let vigente = true
    setCarga('cargando')
    const filtros = !puedeGestionar && solicitanteId ? { solicitante_id: solicitanteId } : {}
    cargar(catalogo, filtros).then(
      (lista) => {
        if (!vigente) return
        setRequests(lista)
        setCarga('lista')
      },
      (error: unknown) => {
        if (!vigente) return
        setErrorCarga(mensajeDeError(error, 'No se pudieron cargar tus peticiones.'))
        setCarga('error')
      },
    )
    return () => {
      vigente = false
    }
  }, [catalogo, solicitanteId, puedeGestionar, cargar])

  useEffect(() => recargar(), [recargar])

  /** Envía una nueva petición al servicio y la agrega a la lista. */
  async function enviar(service: CatalogService, input: NewRequestInput): Promise<ServiceRequest> {
    const nueva = await registrarPeticion(service, input, solicitanteId, catalogo)
    setRequests((actual) => [nueva, ...actual])
    return nueva
  }

  /** Envía la encuesta de satisfacción al servicio y actualiza el estado local. */
  async function responderEncuesta(request: ServiceRequest, input: SurveyInput): Promise<boolean> {
    const survey = await responderEncuestaPeticion(request.id, input)
    const closes = request.status === 'resuelto'
    setRequests((actual) =>
      actual.map((item) =>
        item.id === request.id
          ? { ...item, survey, ...(closes ? { status: 'cerrado' } : {}) }
          : item,
      ),
    )
    return closes
  }

  /** Reabre una petición resuelta en el servicio. */
  async function reabrir(id: string): Promise<void> {
    await reabrirPeticion(id)
    setRequests((actual) =>
      actual.map((item) => (item.id === id ? { ...item, status: 'reabierto' } : item)),
    )
  }

  /** Cancela una petición en el servicio guardando el motivo. */
  async function cancelar(id: string, reason: string): Promise<void> {
    await cancelarPeticion(id, reason)
    setRequests((actual) =>
      actual.map((item) =>
        item.id === id ? { ...item, status: 'cancelado', cancelReason: reason } : item,
      ),
    )
  }

  /** Aprueba una petición pendiente de aprobación desde la cola. */
  async function aprobar(id: string): Promise<ServiceRequest> {
    const actualizada = await aprobarEnCola(id, solicitanteId || 'agente', catalogo)
    setRequests((actual) =>
      actual.map((item) =>
        item.id === id
          ? { ...item, ...actualizada, requester: item.requester || actualizada.requester }
          : item,
      ),
    )
    return actualizada
  }

  /** Rechaza una petición pendiente de aprobación con motivo. */
  async function rechazar(id: string, motivo: string): Promise<ServiceRequest> {
    const actualizada = await rechazarEnCola(id, solicitanteId || 'agente', motivo, catalogo)
    setRequests((actual) =>
      actual.map((item) =>
        item.id === id
          ? { ...item, ...actualizada, requester: item.requester || actualizada.requester }
          : item,
      ),
    )
    return actualizada
  }

  /** Avanza una petición en la cola de atención (`en_proceso` o `resuelto`). */
  async function atenderEnCola(
    request: ServiceRequest,
    siguiente: 'en_proceso' | 'resuelto',
  ): Promise<ServiceRequest> {
    const actualizada = await avanzarEstadoEnCola(request, siguiente, solicitanteId, catalogo)
    setRequests((actual) =>
      actual.map((item) =>
        item.id === request.id
          ? { ...item, ...actualizada, requester: item.requester || actualizada.requester }
          : item,
      ),
    )
    return actualizada
  }

  return {
    carga,
    errorCarga,
    recargar,
    requests,
    enviar,
    responderEncuesta,
    reabrir,
    cancelar,
    aprobar,
    rechazar,
    atenderEnCola,
  }
}
