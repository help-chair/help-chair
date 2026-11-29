import type { BadgeProps } from '@/components/ui/badge'
import type { Articulo, EstadoArticulo } from './types'

// Catálogos y utilidades del módulo. Los artículos vienen siempre de services/knowledge
// (contracts/knowledge/openapi.yaml): aquí no hay datos de ejemplo.

/**
 * Nombre legible de las categorías que ya usa el equipo. El contrato solo entrega el código y las
 * categorías son dinámicas en services/knowledge, así que un código nuevo se muestra tal cual.
 */
const NOMBRES_CATEGORIA: Record<string, string> = {
  red: 'Red y Wi-Fi',
  accesos: 'Accesos y contraseñas',
  correo: 'Correo',
  impresoras: 'Impresoras',
  software: 'Software',
  base_datos: 'Base de datos',
}

export const SIN_CATEGORIA = 'sin_categoria'

export function nombreCategoria(codigo: string | null) {
  if (!codigo) return 'Sin categoría'
  return (
    NOMBRES_CATEGORIA[codigo] ?? codigo.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase())
  )
}

/** Categorías que aparecen en los artículos cargados, ordenadas por nombre. */
export function categoriasPresentes(articulos: Articulo[]) {
  const totales = new Map<string, number>()
  for (const articulo of articulos) {
    const clave = articulo.categoria ?? SIN_CATEGORIA
    totales.set(clave, (totales.get(clave) ?? 0) + 1)
  }
  return [...totales]
    .map(([clave, total]) => ({
      clave,
      nombre: nombreCategoria(clave === SIN_CATEGORIA ? null : clave),
      total,
    }))
    .sort((a, b) => a.nombre.localeCompare(b.nombre, 'es'))
}

export const ESTADOS: Record<
  EstadoArticulo,
  { label: string; plural: string; variant: NonNullable<BadgeProps['variant']> }
> = {
  publicado: { label: 'Publicado', plural: 'Publicados', variant: 'success' },
  borrador: { label: 'Borrador', plural: 'Borradores', variant: 'warning' },
  archivado: { label: 'Archivado', plural: 'Archivados', variant: 'outline' },
}

const formatoFecha = new Intl.DateTimeFormat('es-MX', { day: 'numeric', month: 'short' })

/** «12 nov» */
export function formatFecha(iso: string) {
  return formatoFecha.format(new Date(iso)).replace('.', '')
}

/** Quita la marca de lista o de encabezado de una línea de Markdown: «1. », «- », «* », «## ». */
export function limpiarLineaMarkdown(linea: string) {
  return linea.replace(/^\s*(?:#{1,6}\s+|[-*+]\s+|\d+[.)]\s+)/, '').trim()
}

/** Minúsculas, sin acentos ni guiones: «contrasena» encuentra «contraseña» y «wifi», «Wi-Fi». */
function normalizar(texto: string) {
  return texto.normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/-/g, '').toLowerCase()
}

/** Palabras que no ayudan a encontrar un artículo («no tengo wifi en el edificio» → wifi, edificio). */
const PALABRAS_VACIAS = new Set([
  'como',
  'con',
  'cuando',
  'del',
  'esta',
  'este',
  'las',
  'los',
  'mas',
  'mis',
  'para',
  'pero',
  'por',
  'puedo',
  'que',
  'sin',
  'tengo',
  'una',
  'uno',
])

export interface FiltrosArticulos {
  consulta: string
  /** Clave de `categoriasPresentes` o «todas». */
  categoria: string
  estado: EstadoArticulo | 'todos'
}

/**
 * Busca las palabras de la consulta en los artículos ya cargados (la búsqueda `q` del servicio
 * llega con #275). Una palabra en el título, resumen o categoría vale 2 puntos y en los pasos vale
 * 1. Muestra primero los de más puntos y, a igualdad, los más recientes.
 */
export function buscarArticulos(articulos: Articulo[], filtros: FiltrosArticulos) {
  const palabras = normalizar(filtros.consulta)
    .split(/\s+/)
    .filter((palabra) => palabra.length >= 3 && !PALABRAS_VACIAS.has(palabra))
  return articulos
    .filter(
      (articulo) =>
        filtros.categoria === 'todas' ||
        (articulo.categoria ?? SIN_CATEGORIA) === filtros.categoria,
    )
    .filter((articulo) => filtros.estado === 'todos' || articulo.estado === filtros.estado)
    .map((articulo) => {
      const principal = normalizar(
        [articulo.titulo, articulo.resumen, nombreCategoria(articulo.categoria)].join(' '),
      )
      const resto = normalizar(articulo.pasos.join(' '))
      const puntos = palabras.reduce(
        (total, palabra) =>
          total + (principal.includes(palabra) ? 2 : resto.includes(palabra) ? 1 : 0),
        0,
      )
      return { articulo, puntos }
    })
    .filter(({ puntos }) => palabras.length === 0 || puntos > 0)
    .sort(
      (a, b) =>
        b.puntos - a.puntos || b.articulo.actualizado_en.localeCompare(a.articulo.actualizado_en),
    )
    .map(({ articulo }) => articulo)
}
