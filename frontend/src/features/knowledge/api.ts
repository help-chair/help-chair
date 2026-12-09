// Integración del módulo de Base de Conocimiento con services/knowledge
// (contracts/knowledge/openapi.yaml). Sin datos de ejemplo: si el servicio no responde,
// la pantalla muestra el error y permite reintentar.
import { listarArticulos, type ArticuloContrato } from '@/api/knowledge'
import { leerTodasLasPaginas } from '@/api/paginacion'
import { limpiarLineaMarkdown } from './data'
import type { Articulo } from './types'

/**
 * Pasa un artículo del contrato a la vista de la pantalla. El `contenido` es Markdown: su primera
 * línea es el resumen y el resto son los pasos, sin las marcas de lista («1. », «- »…).
 */
export function articuloContratoAUI(item: ArticuloContrato): Articulo {
  const lineas = item.contenido.split('\n').map(limpiarLineaMarkdown).filter(Boolean)
  return {
    id: item.id,
    titulo: item.titulo.trim() || 'Artículo sin título',
    resumen: lineas[0] ?? '',
    pasos: lineas.slice(1),
    categoria: item.categoria,
    estado: item.estado,
    visibilidad: item.visibilidad,
    actualizado_en: item.actualizado_en,
    publicado_en: item.publicado_en,
  }
}

/** Lee todas las páginas de artículos que el servicio deja ver. */
export async function cargarArticulos(): Promise<Articulo[]> {
  const articulos = await leerTodasLasPaginas((pagina, tamanoPagina) =>
    listarArticulos({ pagina, tamanoPagina }),
  )
  return articulos.map(articuloContratoAUI)
}
