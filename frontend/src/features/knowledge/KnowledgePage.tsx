import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { FilePenLine, Search, SearchX } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/form'
import { cn } from '@/lib/utils'
import { ArticleList } from './ArticleList'
import { ArticleView } from './ArticleView'
import { ESTADOS, buscarArticulos, categoriasPresentes, formatFecha } from './data'
import type { Articulo, EstadoArticulo } from './types'
import { useArticulos } from './useArticulos'

interface KnowledgePageProps {
  /** Para pruebas: reemplaza la carga desde services/knowledge. */
  cargarArticulos?: () => Promise<Articulo[]>
  /** Muestra filtros editoriales y borradores solo a personal de soporte. */
  esSoporte?: boolean
}

const ORDEN_ESTADOS: EstadoArticulo[] = ['publicado', 'borrador', 'archivado']

/**
 * Módulo de Base de Conocimiento (Equipo 5 · Knowledge Management), según el diseño de
 * frontend/docs/knowledge/. Lee los artículos de services/knowledge
 * (contracts/knowledge/openapi.yaml).
 */
export function KnowledgePage({ cargarArticulos, esSoporte = true }: KnowledgePageProps) {
  const modulo = useArticulos(cargarArticulos)
  const buscadorId = useId()
  const [texto, setTexto] = useState('')
  const [consulta, setConsulta] = useState('')
  const [categoria, setCategoria] = useState('todas')
  const [estado, setEstado] = useState<EstadoArticulo | 'todos'>('todos')
  const [abiertoId, setAbiertoId] = useState<string | null>(null)
  const inicioRef = useRef<HTMLDivElement>(null)

  const abierto = modulo.articulos.find((articulo) => articulo.id === abiertoId)
  const resultados = buscarArticulos(modulo.articulos, { consulta, categoria, estado })
  const categorias = categoriasPresentes(modulo.articulos)
  const borradores = modulo.articulos.filter((articulo) => articulo.estado === 'borrador')
  const hayFiltros = Boolean(consulta) || categoria !== 'todas' || estado !== 'todos'

  function buscar(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setConsulta(texto.trim())
  }

  function limpiar() {
    setTexto('')
    setConsulta('')
    setCategoria('todas')
    setEstado('todos')
  }

  // Al abrir o cerrar un artículo, vuelve arriba para que se vea su inicio.
  useEffect(() => {
    inicioRef.current?.scrollIntoView?.({ block: 'start' })
  }, [abiertoId])

  if (abierto) {
    return (
      <div ref={inicioRef} className="scroll-mt-16">
        <ArticleView
          articulo={abierto}
          relacionados={modulo.articulos
            .filter(
              (articulo) =>
                articulo.categoria === abierto.categoria &&
                articulo.id !== abierto.id &&
                articulo.estado === 'publicado',
            )
            .slice(0, 5)}
          onVolver={() => setAbiertoId(null)}
          onAbrir={setAbiertoId}
        />
      </div>
    )
  }

  let titulo = 'Todos los artículos'
  if (consulta) {
    titulo = `${resultados.length} ${resultados.length === 1 ? 'resultado' : 'resultados'} para «${consulta}»`
  } else if (estado !== 'todos') {
    titulo = ESTADOS[estado].plural
  }

  return (
    // `relative` mantiene los textos sr-only (posición absoluta) dentro del área con scroll.
    <div ref={inicioRef} className="relative scroll-mt-16 space-y-6">
      <section
        aria-labelledby="kb-titulo"
        className="space-y-5 rounded-xl bg-gradient-to-r from-indigo-700 via-indigo-800 to-slate-900 p-6 text-white shadow-sm"
      >
        <div className="max-w-3xl space-y-1">
          <h3 id="kb-titulo" className="text-xl font-bold">
            Base de Conocimiento
          </h3>
          <p className="text-sm text-indigo-100">
            Soluciones paso a paso a los problemas más comunes del Service Desk.
          </p>
        </div>
        <form role="search" onSubmit={buscar} className="flex flex-col gap-2 sm:flex-row">
          <label htmlFor={buscadorId} className="sr-only">
            Buscar en la Base de Conocimiento
          </label>
          <div className="relative flex-1">
            <Search
              size={16}
              aria-hidden="true"
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
            />
            <Input
              id={buscadorId}
              type="search"
              value={texto}
              placeholder="Describe tu problema, por ejemplo: no tengo wifi en el edificio B"
              className="h-11 pl-9"
              onChange={(event) => {
                setTexto(event.target.value)
                if (!event.target.value) setConsulta('')
              }}
            />
          </div>
          <Button
            type="submit"
            size="lg"
            className="h-11 bg-white text-indigo-800 hover:bg-indigo-50"
          >
            Buscar solución
          </Button>
        </form>
        {categorias.length > 0 && (
          <div
            className="flex flex-wrap items-center gap-2"
            role="group"
            aria-label="Filtrar por categoría"
          >
            {[
              { clave: 'todas', nombre: 'Todas', total: modulo.articulos.length },
              ...categorias,
            ].map((opcion) => {
              const activa = categoria === opcion.clave
              return (
                <button
                  key={opcion.clave}
                  type="button"
                  aria-pressed={activa}
                  onClick={() => setCategoria(opcion.clave)}
                  className={cn(
                    'rounded-full border px-3 py-1 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white',
                    activa
                      ? 'border-white bg-white text-indigo-800'
                      : 'border-white/30 bg-white/10 text-white hover:bg-white/20',
                  )}
                >
                  {opcion.nombre} · {opcion.total}
                </button>
              )
            })}
          </div>
        )}
      </section>

      {modulo.carga === 'cargando' && (
        <div aria-busy="true" className="space-y-3">
          <p className="sr-only">Cargando artículos…</p>
          {[0, 1, 2].map((indice) => (
            <Card key={indice} className="h-32 animate-pulse bg-slate-50" />
          ))}
        </div>
      )}

      {modulo.carga === 'error' && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-red-800">
          <p className="font-medium">No se pudieron cargar los artículos.</p>
          <p className="mt-1 text-xs text-red-700">{modulo.errorCarga}</p>
          <Button variant="outline" size="sm" className="mt-3" onClick={() => modulo.recargar()}>
            Reintentar
          </Button>
        </div>
      )}

      {modulo.carga === 'lista' && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <section
            aria-labelledby="kb-resultados"
            className={cn('space-y-3', esSoporte ? 'lg:col-span-2' : 'lg:col-span-3')}
          >
            <h4 id="kb-resultados" className="text-base font-semibold text-slate-800">
              {titulo}
            </h4>
            {resultados.length === 0 ? (
              <Card className="flex flex-col items-center justify-center p-8 text-center">
                <SearchX size={40} aria-hidden="true" className="mb-2 text-slate-400" />
                <p className="text-base font-semibold text-slate-800">
                  {modulo.articulos.length === 0
                    ? 'Aún no hay artículos en la Base de Conocimiento'
                    : consulta
                      ? `No encontramos artículos para «${consulta}»`
                      : 'No hay artículos con estos filtros'}
                </p>
                <p className="mb-4 text-sm text-slate-600">
                  {modulo.articulos.length === 0
                    ? 'Los artículos publicados por el equipo de soporte aparecerán aquí.'
                    : 'Prueba con otras palabras o quita los filtros.'}
                </p>
                {hayFiltros && (
                  <Button variant="outline" size="sm" onClick={limpiar}>
                    Limpiar búsqueda
                  </Button>
                )}
              </Card>
            ) : (
              <ArticleList articulos={resultados} onAbrir={setAbiertoId} />
            )}
          </section>

          {esSoporte && (
            <aside className="space-y-6">
              <Card>
                <CardHeader>
                  <CardTitle className="text-base">Estado de los artículos</CardTitle>
                  <CardDescription>Filtra por el estado editorial del artículo</CardDescription>
                </CardHeader>
                <CardContent>
                  <ul className="space-y-1" role="group" aria-label="Filtrar por estado">
                    {(['todos', ...ORDEN_ESTADOS] as const).map((opcion) => {
                      const activa = estado === opcion
                      const total =
                        opcion === 'todos'
                          ? modulo.articulos.length
                          : modulo.articulos.filter((articulo) => articulo.estado === opcion).length
                      return (
                        <li key={opcion}>
                          <button
                            type="button"
                            aria-pressed={activa}
                            onClick={() => setEstado(opcion)}
                            className={cn(
                              'flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                              activa
                                ? 'bg-indigo-50 font-semibold text-indigo-800'
                                : 'text-slate-700 hover:bg-surface-muted',
                            )}
                          >
                            <span>{opcion === 'todos' ? 'Todos' : ESTADOS[opcion].plural}</span>
                            <span className="font-mono text-xs">{total}</span>
                          </button>
                        </li>
                      )
                    })}
                  </ul>
                </CardContent>
              </Card>

              <Card className="border-amber-200">
                <CardHeader>
                  <CardTitle className="flex items-center gap-2 text-base">
                    <FilePenLine size={16} aria-hidden="true" className="text-amber-800" />
                    Borradores por revisar
                  </CardTitle>
                  <CardDescription>
                    Visibles únicamente para el equipo de soporte hasta publicarse
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  {borradores.length === 0 ? (
                    <p className="text-sm text-slate-600">No hay borradores pendientes.</p>
                  ) : (
                    <ul className="space-y-2">
                      {borradores.map((articulo) => (
                        <li
                          key={articulo.id}
                          className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm"
                        >
                          <button
                            type="button"
                            onClick={() => setAbiertoId(articulo.id)}
                            className="rounded text-left font-semibold text-amber-900 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                          >
                            {articulo.titulo}
                          </button>
                          <p className="mt-1 text-xs text-amber-800">
                            Actualizado el{' '}
                            <time dateTime={articulo.actualizado_en}>
                              {formatFecha(articulo.actualizado_en)}
                            </time>
                          </p>
                        </li>
                      ))}
                    </ul>
                  )}
                </CardContent>
              </Card>
            </aside>
          )}
        </div>
      )}
    </div>
  )
}
