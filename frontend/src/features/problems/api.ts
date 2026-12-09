// Integración del módulo de Problemas con services/problems (contracts/problems/openapi.yaml).
// Sin datos de ejemplo: si el servicio no responde, la pantalla muestra el error y permite reintentar.
import { leerTodasLasPaginas } from '@/api/paginacion'
import { listarErroresConocidos, listarIncidentesDeProblema, listarProblemas } from '@/api/problems'
import type { DatosProblemas } from './types'

/**
 * Lee todos los problemas (todas las páginas), todos los errores conocidos y los incidentes
 * vinculados a cada problema. El contrato no expone el análisis de 5 porqués, así que queda vacío.
 */
export async function cargarProblemas(): Promise<DatosProblemas> {
  const [problemas, errores] = await Promise.all([
    leerTodasLasPaginas((pagina, tamanoPagina) => listarProblemas({ pagina, tamanoPagina })),
    leerTodasLasPaginas((pagina, tamanoPagina) => listarErroresConocidos({ pagina, tamanoPagina })),
  ])
  const vinculos = await Promise.all(
    problemas.map((problema) => listarIncidentesDeProblema(problema.id)),
  )
  return {
    problemas,
    incidentes: vinculos.flat(),
    errores,
    analisis: {},
  }
}
