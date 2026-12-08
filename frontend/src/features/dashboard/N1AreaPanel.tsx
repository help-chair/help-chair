import { Flame, Headset, Inbox, Timer } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import type { TabKey } from '@/components/layout/ServiceDeskLayout'

export interface N1Stats {
  incidenciasActivas: number
  sinClasificar: number
  peticionesPorAprobar: number
  peticionesEnProvision: number
  slaPorVencer: number
}

interface N1AreaPanelProps {
  onNavigate: (tab: TabKey) => void
  stats?: N1Stats
}

/**
 * Bloque del Agente N1 (primera línea) dentro del dashboard principal:
 * cola de incidencias y peticiones de la mesa de ayuda, con accesos rápidos.
 */
export function N1AreaPanel({ onNavigate, stats }: N1AreaPanelProps) {
  const activas = stats?.incidenciasActivas ?? 0
  const sinClasificar = stats?.sinClasificar ?? 0
  const porAprobar = stats?.peticionesPorAprobar ?? 0
  const enProvision = stats?.peticionesEnProvision ?? 0
  const slaPorVencer = stats?.slaPorVencer ?? 0
  return (
    <section aria-labelledby="n1-panel-titulo" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="p-2 bg-indigo-50 text-indigo-600 rounded-lg">
            <Headset size={18} aria-hidden="true" />
          </span>
          <div>
            <h3 id="n1-panel-titulo" className="text-base font-semibold text-slate-900">
              Panel de Primera Línea (Agente N1)
            </h3>
            <p className="text-xs text-slate-600">
              Cola de incidencias y peticiones de la mesa de ayuda.
            </p>
          </div>
        </div>
        <Badge variant="outline">Rol: Agente N1 / Mesa de ayuda</Badge>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <Card className="p-5 bg-white border-border">
          <div className="flex items-center justify-between">
            <p className="text-xs font-semibold uppercase text-slate-600">
              Incidencias por Atender
            </p>
            <Flame size={18} className="text-red-600" />
          </div>
          <p className="text-2xl font-bold text-slate-800 mt-2">
            {activas} {activas === 1 ? 'Activa' : 'Activas'}
          </p>
          <p className="text-xs text-slate-600 mt-1">{sinClasificar} sin clasificar</p>
        </Card>

        <Card className="p-5 bg-white border-border">
          <div className="flex items-center justify-between">
            <p className="text-xs font-semibold uppercase text-slate-600">Peticiones por Aprobar</p>
            <Inbox size={18} className="text-purple-600" />
          </div>
          <p className="text-2xl font-bold text-slate-800 mt-2">
            {porAprobar} {porAprobar === 1 ? 'Pendiente' : 'Pendientes'}
          </p>
          <p className="text-xs text-slate-600 mt-1">{enProvision} en atención</p>
        </Card>

        <Card className="p-5 bg-white border-border">
          <div className="flex items-center justify-between">
            <p className="text-xs font-semibold uppercase text-slate-600">
              SLA en Riesgo / Vencido
            </p>
            <Timer size={18} className="text-amber-600" />
          </div>
          <p className="text-2xl font-bold text-slate-800 mt-2">
            {slaPorVencer} {slaPorVencer === 1 ? 'Caso' : 'Casos'}
          </p>
          <p className="text-xs text-slate-600 mt-1">
            {slaPorVencer === 0 ? 'Todos dentro de meta' : 'Requieren atención prioritaria'}
          </p>
        </Card>
      </div>

      <div className="flex flex-wrap gap-3">
        <Button variant="secondary" size="md" onClick={() => onNavigate('incidents')}>
          <Flame size={16} aria-hidden="true" />
          Atender Incidencias
        </Button>
        <Button variant="secondary" size="md" onClick={() => onNavigate('requests')}>
          <Inbox size={16} aria-hidden="true" />
          Atender Peticiones
        </Button>
      </div>
    </section>
  )
}
