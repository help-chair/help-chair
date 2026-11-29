// Tipos del módulo de Base de Conocimiento (ITIL v4 · Knowledge Management).
// La pantalla usa una vista del `Articulo` de contracts/knowledge/openapi.yaml: mismos nombres y
// valores de campo, más `resumen` y `pasos`, que salen del `contenido` en Markdown (ver api.ts).
import type { EstadoArticuloContrato, VisibilidadArticuloContrato } from '@/api/knowledge'

export type EstadoArticulo = EstadoArticuloContrato

/** empresa = lo ven los usuarios de la empresa; soporte = solo el Service Desk. */
export type Visibilidad = VisibilidadArticuloContrato

export interface Articulo {
  /** UUID del contrato. */
  id: string
  titulo: string
  /** Primer párrafo del contenido. */
  resumen: string
  /** Resto del contenido, una línea por paso y sin marcas de lista de Markdown. */
  pasos: string[]
  /** Código local de la categoría (dinámico en services/knowledge), o `null`. */
  categoria: string | null
  estado: EstadoArticulo
  visibilidad: Visibilidad
  /** Fechas en ISO 8601 (UTC). */
  actualizado_en: string
  publicado_en: string | null
}
