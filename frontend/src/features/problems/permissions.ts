import type { UsuarioActual } from '@/features/access/types'
import type { Problema } from './types'

// Adaptador propio: conserva los tipos globales de Accesos y admite su catálogo vigente.
export type SesionProblemas = Pick<UsuarioActual, 'id' | 'rol'> & {
  permisos: readonly string[]
}

/** Ayuda visual; el servicio verifica permisos y responsabilidad en cada solicitud. */
export function permisosProblemas(usuario: SesionProblemas, problema?: Problema) {
  const permisos = new Set(usuario.permisos)
  const escalar = permisos.has('tickets:escalar')
  const resolver = permisos.has('tickets:resolver')
  const tecnico = permisos.has('tickets:atender') && resolver
  const configurar = permisos.has('empresa:configurar')
  const gestionar =
    tecnico && (configurar || (Boolean(usuario.id) && problema?.asignado_a_id === usuario.id))
  return {
    crear: escalar,
    gestionar,
    vincular: escalar,
    tomar: tecnico && Boolean(usuario.id) && problema?.asignado_a_id === '',
    asignar: configurar,
    autoasignar: resolver && Boolean(usuario.id),
  }
}
