// Hook de estado para el módulo de Peticiones.
// Carga desde services/requests; si el servicio no responde, muestra error con reintentar.

import { useCallback, useEffect, useState } from 'react'
import { mensajeDeError } from '@/api/client'
import { cargarPeticiones, registrarPeticion } from './api'
import type { CatalogService, NewRequestInput, ServiceRequest } from './types'

export type EstadoCarga = 'cargando' | 'lista' | 'error'

export function useRequests(
  catalogo: CatalogService[],
  solicitanteId: string,
  cargar: typeof cargarPeticiones = cargarPeticiones,
) {
  const [carga, setCarga] = useState<EstadoCarga>('cargando')
  const [errorCarga, setErrorCarga] = useState('')
  const [requests, setRequests] = useState<ServiceRequest[]>([])

  const recargar = useCallback(() => {
    let vigente = true
    setCarga('cargando')
    cargar(catalogo, solicitanteId ? { solicitante_id: solicitanteId } : {}).then(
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
  }, [catalogo, solicitanteId, cargar])

  useEffect(() => recargar(), [recargar])

  /** Envía una nueva petición al servicio y la agrega optimísticamente. */
  async function enviar(service: CatalogService, input: NewRequestInput): Promise<ServiceRequest> {
    const nueva = await registrarPeticion(service, input, solicitanteId)
    setRequests((actual) => [nueva, ...actual])
    return nueva
  }

  /** Actualiza campos locales de una petición (encuesta, reapertura o cancelación en sesión). */
  function actualizarLocal(id: string, changes: Partial<ServiceRequest>) {
    setRequests((actual) =>
      actual.map((request) => (request.id === id ? { ...request, ...changes } : request)),
    )
  }

  return { carga, errorCarga, recargar, requests, enviar, actualizarLocal }
}
