import { useEffect, useRef, useState, type ReactNode } from 'react'
import {
  Activity,
  Bell,
  BookOpen,
  Flame,
  Inbox,
  KeyRound,
  LayoutDashboard,
  LogOut,
  Menu,
  Server,
  Settings,
  ShieldAlert,
  X,
} from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { ESCRITORIO, useMediaQuery } from '@/lib/useMediaQuery'
import { cn } from '@/lib/utils'
import type { RolId } from '@/features/access/types'

export type TabKey =
  | 'dashboard'
  | 'events'
  | 'requests'
  | 'incidents'
  | 'problems'
  | 'knowledge'
  | 'access'
  | 'settings'

/** Lo mínimo que el cascarón necesita de la sesión; lo entrega Accesos desde `App.tsx`. */
interface UsuarioDeSesion {
  nombre: string
  rol: string
  /** Identificador del rol para personalizar textos (p. ej. el título del dashboard). */
  rolId?: RolId
}

interface ServiceDeskLayoutProps {
  activeTab: TabKey
  onSelectTab: (tab: TabKey) => void
  /** Sesión activa. Si falta, el header muestra el usuario de ejemplo. */
  usuario?: UsuarioDeSesion
  /**
   * Secciones que el rol de la sesión puede ver (navegación según rol).
   * Las calcula Accesos en `features/access/navegacion.ts`. Si falta, se muestran todas.
   */
  secciones?: TabKey[]
  onLogout?: () => void
  children: ReactNode
}

export function ServiceDeskLayout({
  activeTab,
  onSelectTab,
  usuario,
  secciones,
  onLogout,
  children,
}: ServiceDeskLayoutProps) {
  const puedeVer = (seccion: TabKey) => secciones === undefined || secciones.includes(seccion)

  // Menú lateral: fijo desde 1024 px (lg); en pantallas menores se abre con la hamburguesa.
  const escritorio = useMediaQuery(ESCRITORIO)
  const [menuAbierto, setMenuAbierto] = useState(false)
  const botonMenuRef = useRef<HTMLButtonElement>(null)
  const cerrarMenuRef = useRef<HTMLButtonElement>(null)
  const panelMovil = menuAbierto && !escritorio

  // Si la ventana crece a escritorio con el panel abierto, se cierra: ahí el menú ya es fijo.
  useEffect(() => {
    if (escritorio) setMenuAbierto(false)
  }, [escritorio])

  // Con el panel abierto, el foco va a «Cerrar menú» y Escape lo cierra. Al cerrarse, el foco
  // vuelve a la hamburguesa en la limpieza del efecto: para entonces el contenido ya no es `inert`
  // (el navegador no enfoca nada dentro de un bloque inert).
  useEffect(() => {
    if (!panelMovil) return
    const hamburguesa = botonMenuRef.current
    cerrarMenuRef.current?.focus()
    const alPresionar = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setMenuAbierto(false)
    }
    document.addEventListener('keydown', alPresionar)
    return () => {
      document.removeEventListener('keydown', alPresionar)
      hamburguesa?.focus()
    }
  }, [panelMovil])

  function cerrarMenu() {
    setMenuAbierto(false)
  }

  /** Cambia de sección; en móvil también cierra el panel del menú. */
  function seleccionar(tab: TabKey) {
    onSelectTab(tab)
    if (panelMovil) cerrarMenu()
  }

  const puedeOperar = puedeVer('events') || puedeVer('incidents') || puedeVer('problems')
  const puedeAdministrar = puedeVer('access') || puedeVer('settings')

  const getHeaderTitle = () => {
    switch (activeTab) {
      case 'dashboard':
        return usuario?.rolId === 'usuario_final' ? 'Mi espacio' : 'Service Desk · Vista Operativa'
      case 'events':
        return 'Consola de Monitoreo de Eventos'
      case 'requests':
        return 'Gestión de Peticiones de Servicio'
      case 'incidents':
        return 'Gestión de Incidencias'
      case 'problems':
        return 'Gestión de Problemas'
      case 'knowledge':
        return 'Base de Conocimiento (KB)'
      case 'access':
        return 'Gestión de Accesos'
      case 'settings':
        return 'Configuración de la Empresa'
      default:
        return 'Service Desk'
    }
  }

  const iniciales = (usuario?.nombre ?? 'Admin Help Desk')
    .split(' ')
    .map((parte) => parte[0] ?? '')
    .slice(0, 2)
    .join('')
    .toUpperCase()

  const claseBoton = (activo: boolean) =>
    `w-full flex items-center gap-3 px-3 py-2 rounded-lg text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400 ${
      activo
        ? 'bg-indigo-600 text-white shadow-sm'
        : 'text-slate-300 hover:bg-slate-800 hover:text-white'
    }`

  const etiquetaGrupo = 'px-3 py-1.5 text-xs font-semibold uppercase tracking-wider text-slate-400'

  return (
    <div className="flex h-screen bg-slate-100 text-slate-800">
      {/* Fondo del panel del menú en móvil: tocarlo lo cierra. */}
      {panelMovil && (
        <div
          aria-hidden="true"
          className="fixed inset-0 z-30 bg-slate-900/60 lg:hidden"
          onClick={cerrarMenu}
        />
      )}

      {/* Sidebar de navegación: fijo en escritorio; panel deslizable en móvil y tablet. */}
      <aside
        id="menu-lateral"
        {...(panelMovil && { role: 'dialog', 'aria-modal': true, 'aria-label': 'Menú' })}
        className={cn(
          'fixed inset-y-0 left-0 z-40 flex w-64 shrink-0 flex-col justify-between overflow-y-auto bg-slate-900 text-slate-200 shadow-xl transition-[transform,visibility] lg:visible lg:static lg:z-auto lg:translate-x-0',
          // Al abrir, `visibility` cambia sin transición (0s) para poder enfocar «Cerrar menú» de
          // inmediato; al cerrar, espera los 200 ms del deslizamiento antes de ocultar el panel.
          menuAbierto
            ? 'visible translate-x-0 [transition-duration:200ms,0s]'
            : 'invisible -translate-x-full duration-200',
        )}
      >
        <div>
          {/* Logo y contexto de la empresa */}
          <div className="p-5 border-b border-slate-800">
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center space-x-3">
                <div className="w-10 h-10 rounded-lg bg-indigo-600 flex items-center justify-center text-white font-bold shadow-md">
                  HC
                </div>
                <div>
                  <h1 className="font-bold text-base text-white tracking-wide">Help Chair</h1>
                  <p className="text-xs text-slate-400">ITIL v4 Service Desk</p>
                </div>
              </div>
              <button
                ref={cerrarMenuRef}
                type="button"
                aria-label="Cerrar menú"
                onClick={cerrarMenu}
                className="rounded-lg p-2 text-slate-300 hover:bg-slate-800 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400 lg:hidden"
              >
                <X size={18} aria-hidden="true" />
              </button>
            </div>
            <div className="mt-3 inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-slate-800 text-indigo-300 border border-slate-700">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse"></span>
              {window.location.host}
            </div>
          </div>

          {/* Menú principal */}
          <nav aria-label="Secciones del Service Desk" className="p-4 space-y-1">
            <p className={etiquetaGrupo}>Mi espacio</p>
            <button
              onClick={() => seleccionar('dashboard')}
              aria-current={activeTab === 'dashboard' ? 'page' : undefined}
              className={claseBoton(activeTab === 'dashboard')}
            >
              <LayoutDashboard size={18} aria-hidden="true" />
              Dashboard Principal
            </button>
            {puedeVer('requests') && (
              <button
                onClick={() => seleccionar('requests')}
                aria-current={activeTab === 'requests' ? 'page' : undefined}
                className={claseBoton(activeTab === 'requests')}
              >
                <Inbox
                  size={18}
                  aria-hidden="true"
                  className={activeTab === 'requests' ? '' : 'text-purple-400'}
                />
                <span>Peticiones</span>
              </button>
            )}
            {puedeVer('knowledge') && (
              <button
                onClick={() => seleccionar('knowledge')}
                aria-current={activeTab === 'knowledge' ? 'page' : undefined}
                className={claseBoton(activeTab === 'knowledge')}
              >
                <BookOpen
                  size={18}
                  aria-hidden="true"
                  className={activeTab === 'knowledge' ? '' : 'text-emerald-400'}
                />
                <span>Base de Conocimiento</span>
              </button>
            )}

            {puedeOperar && (
              <>
                <p className={`pt-4 ${etiquetaGrupo}`}>Operación</p>
                {puedeVer('events') && (
                  <button
                    onClick={() => seleccionar('events')}
                    aria-current={activeTab === 'events' ? 'page' : undefined}
                    className={claseBoton(activeTab === 'events')}
                  >
                    <Activity size={18} aria-hidden="true" />
                    Gestión de Eventos
                  </button>
                )}
                {puedeVer('incidents') && (
                  <button
                    onClick={() => seleccionar('incidents')}
                    aria-current={activeTab === 'incidents' ? 'page' : undefined}
                    className={claseBoton(activeTab === 'incidents')}
                  >
                    <Flame
                      size={18}
                      aria-hidden="true"
                      className={activeTab === 'incidents' ? '' : 'text-red-400'}
                    />
                    <span>Incidencias</span>
                  </button>
                )}
                {puedeVer('problems') && (
                  <button
                    onClick={() => seleccionar('problems')}
                    aria-current={activeTab === 'problems' ? 'page' : undefined}
                    className={claseBoton(activeTab === 'problems')}
                  >
                    <ShieldAlert
                      size={18}
                      aria-hidden="true"
                      className={activeTab === 'problems' ? '' : 'text-amber-400'}
                    />
                    <span>Problemas</span>
                  </button>
                )}
              </>
            )}

            {puedeAdministrar && (
              <>
                <p className={`pt-4 ${etiquetaGrupo}`}>Administración</p>
                {puedeVer('access') && (
                  <button
                    onClick={() => seleccionar('access')}
                    aria-current={activeTab === 'access' ? 'page' : undefined}
                    className={claseBoton(activeTab === 'access')}
                  >
                    <KeyRound
                      size={18}
                      aria-hidden="true"
                      className={activeTab === 'access' ? '' : 'text-indigo-300'}
                    />
                    <span>Accesos</span>
                  </button>
                )}
                {puedeVer('settings') && (
                  <button
                    onClick={() => seleccionar('settings')}
                    aria-current={activeTab === 'settings' ? 'page' : undefined}
                    className={claseBoton(activeTab === 'settings')}
                  >
                    <Settings
                      size={18}
                      aria-hidden="true"
                      className={activeTab === 'settings' ? '' : 'text-indigo-300'}
                    />
                    <span>Configuración</span>
                  </button>
                )}
              </>
            )}
          </nav>
        </div>

        {/* Footer del sidebar */}
        <div className="p-4 border-t border-slate-800">
          <div className="flex items-center gap-3 px-3 py-2 text-sm text-slate-400">
            <Server size={16} aria-hidden="true" />
            <span className="text-xs">Stack: K8s Namespace Activo</span>
          </div>
        </div>
      </aside>

      {/* Contenedor Principal */}
      {/* min-w-0: las tablas anchas hacen scroll dentro de su tarjeta sin ensanchar la página. */}
      <main
        inert={panelMovil || undefined}
        className={cn(
          'flex min-w-0 flex-1 flex-col overflow-y-auto',
          panelMovil && 'overflow-hidden',
        )}
      >
        {/* Header superior */}
        <header className="h-16 bg-white border-b border-border px-4 sm:px-6 lg:px-8 flex items-center justify-between gap-3 sticky top-0 z-10 shrink-0">
          <div className="flex min-w-0 items-center gap-3">
            {!escritorio && <h1 className="sr-only">Help Chair</h1>}
            <button
              ref={botonMenuRef}
              type="button"
              aria-label="Abrir menú"
              aria-controls="menu-lateral"
              aria-expanded={panelMovil}
              onClick={() => setMenuAbierto(true)}
              className="-ml-1 rounded-lg p-2 text-slate-700 hover:bg-surface-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring lg:hidden"
            >
              <Menu size={20} aria-hidden="true" />
            </button>
            <h2 className="truncate text-base font-semibold text-slate-800 sm:text-lg">
              {getHeaderTitle()}
            </h2>
            <Badge variant="outline" className="hidden shrink-0 md:inline-flex">
              Gateway del Stack
            </Badge>
          </div>

          <div className="flex shrink-0 items-center gap-2 sm:gap-4">
            <button
              type="button"
              aria-label="Notificaciones"
              className="relative p-2 text-slate-600 hover:text-slate-800 hover:bg-surface-muted rounded-full transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <Bell size={18} aria-hidden="true" />
              <span
                aria-hidden="true"
                className="absolute top-1.5 right-1.5 w-2 h-2 bg-red-500 rounded-full ring-2 ring-white"
              ></span>
            </button>
            <div className="flex items-center gap-2 pl-2 sm:pl-4 border-l border-border">
              <div
                aria-hidden="true"
                className="w-8 h-8 rounded-full bg-slate-800 text-white flex items-center justify-center font-medium text-xs"
              >
                {iniciales}
              </div>
              <div className="hidden text-left text-xs md:block">
                <p className="font-semibold text-slate-700">
                  {usuario?.nombre ?? 'Admin Help Desk'}
                </p>
                <p className="text-slate-600">{usuario?.rol ?? 'Service Desk Lead'}</p>
              </div>
              {onLogout && (
                <Button
                  variant="ghost"
                  size="sm"
                  className="ml-1 sm:ml-2"
                  aria-label="Salir"
                  onClick={onLogout}
                >
                  <LogOut size={16} aria-hidden="true" />
                  <span className="hidden sm:inline">Salir</span>
                </Button>
              )}
            </div>
          </div>
        </header>

        {/* Cuerpo de la vista activa */}
        <div className="p-4 sm:p-6 lg:p-8 max-w-7xl mx-auto w-full">{children}</div>
      </main>
    </div>
  )
}
