import { useCallback, useEffect, useState } from 'react'
import { mensajeDeError } from '@/api/client'
import { cargarArticulos } from './api'
import type { Articulo } from './types'

// Estado del módulo: los artículos vienen de services/knowledge. El contrato v0 no tiene
// endpoints de consultas ni de valoraciones, así que la pantalla no inventa esos datos.

export type EstadoCarga = 'cargando' | 'lista' | 'error'

export function useArticulos(cargar: () => Promise<Articulo[]> = cargarArticulos) {
  const [carga, setCarga] = useState<EstadoCarga>('cargando')
  const [errorCarga, setErrorCarga] = useState('')
  const [articulos, setArticulos] = useState<Articulo[]>([])

  const recargar = useCallback(() => {
    let vigente = true
    setCarga('cargando')
    cargar().then(
      (nuevos) => {
        if (!vigente) return
        setArticulos(nuevos)
        setCarga('lista')
      },
      (error: unknown) => {
        if (!vigente) return
        setErrorCarga(mensajeDeError(error, 'Verifica tu conexión con la Base de Conocimiento.'))
        setCarga('error')
      },
    )
    return () => {
      vigente = false
    }
  }, [cargar])

  useEffect(() => recargar(), [recargar])

  return { carga, errorCarga, recargar, articulos }
}
