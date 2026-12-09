import { useEffect, useState } from 'react'
import {
  logout as cerrarSesionEnAccesos,
  setAccessToken,
  setRefreshToken,
  subscribeSession,
} from '@/api/access'
import { ServiceDeskLayout, type TabKey } from '@/components/layout/ServiceDeskLayout'
import { useHasRole } from '@/auth/roleGuard'

import LoginPage from '@/features/access/LoginPage'
import { OnboardingWizard } from '@/features/access/OnboardingWizard'
import { UsersPage } from '@/features/access/UsersPage'
import { seccionInicial, seccionesVisibles } from '@/features/access/navegacion'
import { NOMBRE_ROL } from '@/features/access/roles'
import type { Sesion } from '@/features/access/types'
import { DashboardPage } from '@/features/dashboard/DashboardPage'
import { EventsConfigPage } from '@/features/events/EventsConfigPage'
import { EventsPage } from '@/features/events/EventsPage'
import { RequestsPage } from '@/features/requests/RequestsPage'
import { IncidentsPage } from '@/features/incidents/IncidentsPage'
import { ProblemsPage } from '@/features/problems/ProblemsPage'
import { KnowledgePage } from '@/features/knowledge/KnowledgePage'

export default function App() {
  const [activeTab, setActiveTab] = useState<TabKey>('dashboard')
  const [sesion, setSesion] = useState<Sesion | null>(null)
  /** Permite seguir al Service Desk sin terminar el asistente; vuelve a salir al siguiente ingreso. */
  const [onboardingOmitido, setOnboardingOmitido] = useState(false)

  // Vínculos cruzados entre módulos del Service Desk
  const [focoIncidente, setFocoIncidente] = useState<string | null>(null)
  const [focoProblema, setFocoProblema] = useState<number | null>(null)
  const [focoArticulo, setFocoArticulo] = useState<string | null>(null)
  const [vistaPeticiones, setVistaPeticiones] = useState<'catalogo' | 'mis-peticiones' | 'cola'>(
    'catalogo',
  )

  useEffect(() => subscribeSession(setSesion), [])

  // Hooks MUST be called unconditionally (before any early return).
  const userRole = sesion?.usuario?.rol
  const canViewRequests = useHasRole(
    ['administrador', 'usuario_final', 'agente_n1', 'agente_n2'],
    userRole,
  )

  if (!sesion) {
    return (
      <LoginPage
        onAuthenticated={(nueva) => {
          setSesion(nueva)
          setActiveTab(seccionInicial(nueva.usuario.permisos))
        }}
      />
    )
  }

  // Configuración inicial de la empresa: solo al administrador y solo mientras esté pendiente.
  const debeConfigurar =
    !sesion.usuario.onboarding_completed &&
    sesion.usuario.permisos.includes('empresa:configurar') &&
    !onboardingOmitido

  if (debeConfigurar) {
    return (
      <OnboardingWizard
        usuario={sesion.usuario}
        onCompletado={(usuario) => setSesion({ ...sesion, usuario })}
        onOmitir={() => setOnboardingOmitido(true)}
      />
    )
  }

  const secciones = seccionesVisibles(sesion.usuario.permisos)
  const tabActual = secciones.includes(activeTab)
    ? activeTab
    : seccionInicial(sesion.usuario.permisos)

  // Recargar las vistas descarta datos y formularios de una autorización anterior.
  const authorizationKey = JSON.stringify([
    sesion.usuario.id,
    sesion.usuario.rol,
    [...sesion.usuario.permisos].sort(),
  ])

  function navegarASeccion(tab: TabKey) {
    setFocoIncidente(null)
    setFocoProblema(null)
    setFocoArticulo(null)
    setVistaPeticiones('catalogo')
    setActiveTab(tab)
  }

  function abrirIncidente(codigo: string) {
    setFocoIncidente(codigo)
    setActiveTab('incidents')
  }

  function abrirProblema(id: number) {
    setFocoProblema(id)
    setActiveTab('problems')
  }

  function abrirArticulo(id: string) {
    setFocoArticulo(id)
    setActiveTab('knowledge')
  }

  function abrirColaPeticiones() {
    setVistaPeticiones(sesion?.usuario.permisos.includes('tickets:atender') ? 'cola' : 'catalogo')
    setActiveTab('requests')
  }

  function salir() {
    if (sesion) void cerrarSesionEnAccesos(sesion.refresco).catch(() => undefined)
    setAccessToken(null)
    setRefreshToken(null)
    setSesion(null)
    navegarASeccion('dashboard')
  }

  return (
    <ServiceDeskLayout
      activeTab={tabActual}
      onSelectTab={navegarASeccion}
      usuario={{
        nombre: sesion.usuario.nombre,
        rol: NOMBRE_ROL[sesion.usuario.rol],
        rolId: sesion.usuario.rol,
      }}
      secciones={secciones}
      onLogout={salir}
    >
      {tabActual === 'dashboard' && (
        <DashboardPage
          onNavigate={navegarASeccion}
          secciones={secciones}
          rolId={sesion.usuario.rol}
          usuarioId={sesion.usuario.id}
          onOpenArticle={abrirArticulo}
        />
      )}
      {tabActual === 'events' && (
        <EventsPage
          puedeGestionar={sesion.usuario.permisos.includes('tickets:atender')}
          usuarioId={sesion.usuario.id}
          onOpenIncident={abrirIncidente}
          onOpenProblem={abrirProblema}
          onOpenRequests={abrirColaPeticiones}
        />
      )}
      {tabActual === 'requests' &&
        (canViewRequests ? (
          <RequestsPage
            puedeGestionar={sesion.usuario.permisos.includes('tickets:atender')}
            solicitanteId={sesion.usuario.id}
            initialView={vistaPeticiones}
          />
        ) : (
          <div className="p-4 text-center text-red-600">
            No tienes permiso para ver solicitudes.
          </div>
        ))}
      {tabActual === 'access' && <UsersPage usuario={sesion.usuario} />}
      {tabActual === 'settings' &&
        (sesion.usuario.permisos.includes('empresa:configurar') ? (
          <EventsConfigPage />
        ) : (
          <div role="alert" className="p-4 text-center text-red-600">
            No tienes permiso para configurar la empresa.
          </div>
        ))}
      {tabActual === 'incidents' && (
        <IncidentsPage
          agenteId={sesion.usuario.id}
          initialHighlightId={focoIncidente}
          onOpenProblem={abrirProblema}
        />
      )}
      {tabActual === 'problems' && (
        <ProblemsPage
          key={authorizationKey}
          usuario={sesion.usuario}
          initialProblemId={focoProblema}
          onOpenIncident={abrirIncidente}
          onOpenArticle={abrirArticulo}
        />
      )}
      {tabActual === 'knowledge' && (
        <KnowledgePage
          key={authorizationKey}
          esSoporte={sesion.usuario.permisos.includes('tickets:atender')}
          puedePublicar={
            sesion.usuario.permisos.includes('tickets:atender') &&
            sesion.usuario.permisos.includes('tickets:escalar') &&
            (sesion.usuario.permisos.includes('tickets:resolver') ||
              sesion.usuario.rol === 'administrador' ||
              sesion.usuario.rol === 'agente_n2')
          }
          initialArticleId={focoArticulo}
          onRequestSupport={() =>
            navegarASeccion(secciones.includes('requests') ? 'requests' : 'incidents')
          }
        />
      )}
    </ServiceDeskLayout>
  )
}
