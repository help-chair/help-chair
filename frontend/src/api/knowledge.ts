// API de Base de Conocimiento. Contrato: contracts/knowledge/openapi.yaml (Equipo 5).
import { apiGet, apiPatch, apiPost, apiPut } from './client'

const BASE = '/api/knowledge/v1'

export type EstadoArticuloContrato = 'borrador' | 'publicado' | 'archivado'
export type VisibilidadArticuloContrato = 'empresa' | 'soporte'

export interface ArticuloContrato {
  id: string
  titulo: string
  contenido: string
  categoria: string | null
  estado: EstadoArticuloContrato
  visibilidad: VisibilidadArticuloContrato
  autor_id: string | null
  creado_en: string
  actualizado_en: string
  publicado_en: string | null
  archivado_en: string | null
}

export interface PaginaArticulos {
  count: number
  next: string | null
  previous: string | null
  results: ArticuloContrato[]
}

export interface ArticuloCrearInput {
  titulo?: string
  contenido?: string
  categoria?: string | null
  visibilidad?: VisibilidadArticuloContrato
}

export type ArticuloActualizarInput = ArticuloCrearInput

export interface UsoArticuloContrato {
  id: number
  interaccion_id: string
  articulo_id: string
  registrado_en: string
}

export interface ValoracionArticuloContrato {
  articulo_id: string
  interaccion_id: string
  util: boolean
  creado_en: string
  actualizado_en: string
}

export function listarArticulos(
  filtros: {
    q?: string
    categoria?: string
    estado?: EstadoArticuloContrato
    pagina?: number
    tamanoPagina?: number
  } = {},
) {
  const query = new URLSearchParams()
  if (filtros.q) query.set('q', filtros.q)
  if (filtros.categoria) query.set('categoria', filtros.categoria)
  if (filtros.estado) query.set('estado', filtros.estado)
  // El contrato llama a la paginación `page` y `page_size`.
  if (filtros.pagina) query.set('page', String(filtros.pagina))
  if (filtros.tamanoPagina) query.set('page_size', String(filtros.tamanoPagina))
  const sufijo = query.toString()
  return apiGet<PaginaArticulos>(`${BASE}/articulos/${sufijo ? `?${sufijo}` : ''}`)
}

export function crearArticulo(entrada: ArticuloCrearInput) {
  return apiPost<ArticuloContrato>(`${BASE}/articulos/`, entrada)
}

export function actualizarArticulo(id: string, cambios: ArticuloActualizarInput) {
  return apiPatch<ArticuloContrato>(`${BASE}/articulos/${encodeURIComponent(id)}/`, cambios)
}

export function publicarArticulo(id: string) {
  return apiPost<ArticuloContrato>(`${BASE}/articulos/${encodeURIComponent(id)}/publicar/`, {})
}

export function archivarArticulo(id: string) {
  return apiPost<ArticuloContrato>(`${BASE}/articulos/${encodeURIComponent(id)}/archivar/`, {})
}

export function registrarUsoArticulo(id: string, interaccion_id: string) {
  return apiPost<UsoArticuloContrato>(`${BASE}/articulos/${encodeURIComponent(id)}/usos/`, {
    interaccion_id,
  })
}

export function valorarArticulo(id: string, interaccion_id: string, util: boolean) {
  return apiPut<ValoracionArticuloContrato>(
    `${BASE}/articulos/${encodeURIComponent(id)}/usos/${encodeURIComponent(interaccion_id)}/valoracion/`,
    { util },
  )
}
