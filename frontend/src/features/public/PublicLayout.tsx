import type { ReactNode } from 'react'
import { ArrowUp, LogIn } from 'lucide-react'
import { Link } from '@/components/Link'
import { cn } from '@/lib/utils'

export const ctaClass =
  'inline-flex items-center justify-center gap-2 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground shadow-sm transition-colors hover:bg-primary-hover focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary'

export const inputClass =
  'mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1'

/** Secciones de la landing a las que se puede saltar desde el encabezado. */
const LANDING_SECTIONS = [
  { id: 'que-hacemos', label: 'Qué hacemos' },
  { id: 'como-funciona', label: 'Cómo funciona' },
  { id: 'quienes-somos', label: 'Quiénes somos' },
]

/** Módulos del Service Desk, para el pie de página (los mismos de «Qué hacemos»). */
const MODULES = [
  'Gestión de Eventos',
  'Peticiones de servicio',
  'Incidencias',
  'Problemas',
  'Base de Conocimiento',
  'Accesos y roles',
]

const footerLink =
  'rounded text-sm text-slate-600 transition-colors hover:text-primary focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary'

function FooterHeading({ id, children }: { id: string; children: ReactNode }) {
  return (
    <h2 id={id} className="text-xs font-semibold uppercase tracking-wider text-slate-900">
      {children}
    </h2>
  )
}

function Logo() {
  return (
    <Link
      to="/"
      className="flex shrink-0 items-center gap-2.5 rounded-lg font-bold text-slate-900 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-primary"
    >
      <span
        aria-hidden="true"
        className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary text-sm text-primary-foreground shadow-sm"
      >
        HC
      </span>
      {/* Debajo de 360 px no cabe junto a «Entrar» y «Registrar»: queda solo para lectores. */}
      <span className="whitespace-nowrap max-[359px]:sr-only">Help Chair</span>
    </Link>
  )
}

interface PublicLayoutProps {
  children: ReactNode
  /** La landing ocupa todo el ancho y muestra los accesos a sus secciones. */
  landing?: boolean
}

export function PublicLayout({ children, landing = false }: PublicLayoutProps) {
  return (
    <div id="inicio" className="min-h-screen bg-slate-50 text-slate-800">
      <a
        href="#contenido"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-white focus:px-4 focus:py-2 focus:text-sm focus:font-medium focus:shadow-md"
      >
        Saltar al contenido
      </a>

      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/90 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-2 px-4 sm:gap-4">
          <Logo />
          {landing && (
            <nav aria-label="Secciones" className="hidden items-center gap-6 text-sm md:flex">
              {LANDING_SECTIONS.map((section) => (
                <a
                  key={section.id}
                  href={`#${section.id}`}
                  className="text-slate-600 transition-colors hover:text-slate-900"
                >
                  {section.label}
                </a>
              ))}
            </nav>
          )}
          <nav aria-label="Principal" className="flex items-center gap-2 text-sm sm:gap-3">
            <Link
              to="/entrar"
              className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg px-2 py-2 font-medium text-slate-700 transition-colors hover:bg-slate-100 hover:text-slate-900 sm:px-3"
            >
              <LogIn size={16} aria-hidden="true" />
              <span>
                Entrar<span className="sr-only sm:not-sr-only"> a mi empresa</span>
              </span>
            </Link>
            <Link to="/registro" className={cn(ctaClass, 'whitespace-nowrap px-3 sm:px-4')}>
              <span>
                Registrar<span className="sr-only sm:not-sr-only"> mi empresa</span>
              </span>
            </Link>
          </nav>
        </div>
      </header>

      <main id="contenido" className={cn(!landing && 'mx-auto max-w-5xl px-4 py-10')}>
        {children}
      </main>

      <footer className="border-t border-slate-200 bg-white">
        <div className="mx-auto max-w-6xl px-4 py-12">
          <div className="grid grid-cols-2 gap-x-6 gap-y-10 lg:grid-cols-[1.4fr_1fr_1fr_1.2fr] lg:gap-8">
            <div className="col-span-2 space-y-4 lg:col-span-1">
              <Logo />
              <p className="max-w-xs text-sm text-slate-600">
                Service Desk multiempresa alineado a ITIL v4: cada empresa con su propio subdominio
                y su propio stack aislado.
              </p>
            </div>

            <nav aria-labelledby="pie-conoce">
              <FooterHeading id="pie-conoce">Conoce Help Chair</FooterHeading>
              <ul className="mt-4 space-y-3">
                {LANDING_SECTIONS.map((section) => (
                  <li key={section.id}>
                    {/* Fuera de la landing, las secciones llevan de vuelta a la página principal. */}
                    <a href={landing ? `#${section.id}` : `/#${section.id}`} className={footerLink}>
                      {section.label}
                    </a>
                  </li>
                ))}
              </ul>
            </nav>

            <nav aria-labelledby="pie-empresa">
              <FooterHeading id="pie-empresa">Tu empresa</FooterHeading>
              <ul className="mt-4 space-y-3">
                <li>
                  <Link to="/registro" className={footerLink}>
                    Registrar mi empresa
                  </Link>
                </li>
                <li>
                  <Link to="/entrar" className={footerLink}>
                    Entrar a mi empresa
                  </Link>
                </li>
              </ul>
            </nav>

            <section aria-labelledby="pie-modulos" className="col-span-2 lg:col-span-1">
              <FooterHeading id="pie-modulos">Módulos ITIL v4</FooterHeading>
              <ul className="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 text-sm text-slate-600 lg:grid-cols-1">
                {MODULES.map((module) => (
                  <li key={module}>{module}</li>
                ))}
              </ul>
            </section>
          </div>

          <div className="mt-10 flex flex-col gap-4 border-t border-slate-200 pt-6 text-xs text-slate-600 sm:flex-row sm:items-center sm:justify-between">
            <p>
              © {new Date().getFullYear()} Help Chair · Proyecto académico-profesional del Centro de
              Enseñanza Técnica Industrial (CETI).
            </p>
            <a
              href="#inicio"
              className="inline-flex w-fit items-center gap-1 rounded font-medium text-slate-700 transition-colors hover:text-primary focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
            >
              Volver arriba
              <ArrowUp size={14} aria-hidden="true" />
            </a>
          </div>
        </div>
      </footer>
    </div>
  )
}
