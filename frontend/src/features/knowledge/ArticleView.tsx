import { ArrowLeft, FileText, Globe, Lock } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { ESTADOS, formatFecha, nombreCategoria } from './data'
import type { Articulo } from './types'

interface ArticleViewProps {
  articulo: Articulo
  relacionados: Articulo[]
  onVolver: () => void
  onAbrir: (articuloId: string) => void
}

/** Lector de un artículo: resumen, pasos y qué hacer si no funciona. */
export function ArticleView({ articulo, relacionados, onVolver, onAbrir }: ArticleViewProps) {
  const empresa = articulo.visibilidad === 'empresa'
  const base = `kb-${articulo.id}`
  const secciones = [
    articulo.resumen && ['resumen', '¿De qué trata?'],
    articulo.pasos.length > 0 && ['pasos', 'Pasos'],
    ['sigue', '¿Sigue sin funcionar?'],
  ].filter((seccion): seccion is string[] => Boolean(seccion))

  return (
    <div className="space-y-6">
      <Button variant="ghost" size="sm" className="-ml-3 text-primary" onClick={onVolver}>
        <ArrowLeft size={16} aria-hidden="true" />
        Volver a la Base de Conocimiento
      </Button>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Card className="p-6 sm:p-8 lg:col-span-2">
          <article className="max-w-prose space-y-6">
            <header className="space-y-3">
              <div className="flex flex-wrap items-center gap-2">
                <Badge>{nombreCategoria(articulo.categoria)}</Badge>
                <Badge variant={empresa ? 'success' : 'default'}>
                  {empresa ? (
                    <Globe size={12} aria-hidden="true" />
                  ) : (
                    <Lock size={12} aria-hidden="true" />
                  )}
                  {empresa ? 'Empresa' : 'Solo soporte'}
                </Badge>
                {articulo.estado !== 'publicado' && (
                  <Badge variant={ESTADOS[articulo.estado].variant}>
                    {ESTADOS[articulo.estado].label}
                  </Badge>
                )}
              </div>
              <h3 className="text-2xl font-bold text-slate-900">{articulo.titulo}</h3>
              <p className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-slate-500">
                <span>
                  Actualizado el{' '}
                  <time dateTime={articulo.actualizado_en}>
                    {formatFecha(articulo.actualizado_en)}
                  </time>
                </span>
                {articulo.publicado_en && (
                  <span>
                    Publicado el{' '}
                    <time dateTime={articulo.publicado_en}>
                      {formatFecha(articulo.publicado_en)}
                    </time>
                  </span>
                )}
              </p>
            </header>

            {articulo.resumen && (
              <section aria-labelledby={`${base}-resumen`} className="space-y-2">
                <h4 id={`${base}-resumen`} className="text-base font-semibold text-slate-800">
                  ¿De qué trata?
                </h4>
                <p className="text-sm text-slate-700">{articulo.resumen}</p>
              </section>
            )}

            {articulo.pasos.length > 0 && (
              <section aria-labelledby={`${base}-pasos`} className="space-y-3">
                <h4 id={`${base}-pasos`} className="text-base font-semibold text-slate-800">
                  Pasos
                </h4>
                <ol className="space-y-3">
                  {articulo.pasos.map((paso, indice) => (
                    <li key={`${indice}-${paso}`} className="flex gap-3 text-sm text-slate-700">
                      <span
                        aria-hidden="true"
                        className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary text-xs font-bold text-white"
                      >
                        {indice + 1}
                      </span>
                      <span className="pt-0.5">{paso}</span>
                    </li>
                  ))}
                </ol>
              </section>
            )}

            <section aria-labelledby={`${base}-sigue`} className="space-y-2">
              <h4 id={`${base}-sigue`} className="text-base font-semibold text-slate-800">
                ¿Sigue sin funcionar?
              </h4>
              <p className="text-sm text-slate-700">
                Registra una incidencia con el Service Desk y menciona este artículo.
              </p>
            </section>
          </article>
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">En este artículo</CardTitle>
            </CardHeader>
            <CardContent>
              <nav aria-label="Secciones del artículo">
                <ul className="space-y-1 text-sm">
                  {secciones.map(([id, texto]) => (
                    <li key={id}>
                      <a
                        href={`#${base}-${id}`}
                        className="block rounded-lg px-2 py-1.5 text-slate-700 hover:bg-surface-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      >
                        {texto}
                      </a>
                    </li>
                  ))}
                </ul>
              </nav>
            </CardContent>
          </Card>

          {relacionados.length > 0 && (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Artículos relacionados</CardTitle>
              </CardHeader>
              <CardContent>
                <ul className="space-y-2">
                  {relacionados.map((relacionado) => (
                    <li key={relacionado.id} className="flex items-start gap-2">
                      <FileText
                        size={16}
                        aria-hidden="true"
                        className="mt-0.5 shrink-0 text-emerald-700"
                      />
                      <button
                        type="button"
                        onClick={() => onAbrir(relacionado.id)}
                        className="rounded text-left text-sm font-medium text-slate-700 hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      >
                        {relacionado.titulo}
                      </button>
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          )}
        </div>
      </div>
    </div>
  )
}
