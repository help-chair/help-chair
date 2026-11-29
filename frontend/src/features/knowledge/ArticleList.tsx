import { FileText, Globe, Lock } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Card } from '@/components/ui/card'
import { ESTADOS, formatFecha, nombreCategoria } from './data'
import type { Articulo } from './types'

interface ArticleListProps {
  articulos: Articulo[]
  onAbrir: (articuloId: string) => void
}

/** Tarjetas de artículos: título, resumen, categoría, audiencia y estado. */
export function ArticleList({ articulos, onAbrir }: ArticleListProps) {
  return (
    <ul className="space-y-3">
      {articulos.map((articulo) => {
        const empresa = articulo.visibilidad === 'empresa'
        return (
          <li key={articulo.id}>
            <Card className="flex items-start gap-4 p-5 transition-colors hover:border-primary/40">
              <span className="shrink-0 rounded-lg bg-emerald-50 p-2.5 text-emerald-700">
                <FileText size={20} aria-hidden="true" />
              </span>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <h4 className="text-base font-semibold text-slate-800">
                    <button
                      type="button"
                      onClick={() => onAbrir(articulo.id)}
                      className="rounded text-left hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      {articulo.titulo}
                    </button>
                  </h4>
                  {articulo.estado !== 'publicado' && (
                    <Badge variant={ESTADOS[articulo.estado].variant}>
                      {ESTADOS[articulo.estado].label}
                    </Badge>
                  )}
                </div>
                {articulo.resumen && (
                  <p className="mt-1 max-w-prose text-sm text-slate-600">{articulo.resumen}</p>
                )}
                <p className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500">
                  <span className="rounded-md bg-slate-100 px-2 py-0.5 font-medium text-slate-700">
                    {nombreCategoria(articulo.categoria)}
                  </span>
                  <span className="inline-flex items-center gap-1">
                    {empresa ? (
                      <Globe size={14} aria-hidden="true" />
                    ) : (
                      <Lock size={14} aria-hidden="true" />
                    )}
                    {empresa ? 'Empresa' : 'Solo soporte'}
                  </span>
                  <span>
                    Actualizado el{' '}
                    <time dateTime={articulo.actualizado_en}>
                      {formatFecha(articulo.actualizado_en)}
                    </time>
                  </span>
                </p>
              </div>
            </Card>
          </li>
        )
      })}
    </ul>
  )
}
