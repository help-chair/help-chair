// Paginación de los contratos de Problemas y Base de Conocimiento: `page` (desde 1) y `page_size`
// (de 1 a 100); cada respuesta trae `count`, `next`, `previous` y `results`.

export interface PaginaDelContrato<T> {
  count: number
  next: string | null
  previous: string | null
  results: T[]
}

/** El máximo que aceptan los contratos por página. */
export const TAMANO_PAGINA_MAXIMO = 100

/**
 * Lee todas las páginas de una lista. Avanza con `page` mientras la respuesta traiga `next`; no
 * sigue la URL de `next` porque el backend la arma con su propio host y el navegador debe pasar
 * siempre por el proxy `/api`.
 */
export async function leerTodasLasPaginas<T>(
  leer: (pagina: number, tamanoPagina: number) => Promise<PaginaDelContrato<T>>,
): Promise<T[]> {
  const elementos: T[] = []
  for (let pagina = 1; ; pagina += 1) {
    const respuesta = await leer(pagina, TAMANO_PAGINA_MAXIMO)
    elementos.push(...respuesta.results)
    if (!respuesta.next || respuesta.results.length === 0) return elementos
  }
}
