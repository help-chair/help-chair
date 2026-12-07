import type { UsuarioActual } from '@/features/access/types'
import type { Problema } from './types'

export type SesionProblemas = Pick<UsuarioActual, 'id' | 'rol' | 'permisos'>

/** Ayuda visual; el servicio verifica la autorización en cada solicitud. */
export function permisosProblemas(usuario: SesionProblemas, problema?: Problema) {
  const escalar = usuario.permisos.includes('tickets:escalar')
  const atender = usuario.permisos.includes('tickets:atender')
  const agente = ['administrador', 'agente_n2', 'agente_n1'].includes(usuario.rol)
  const gestionar =
    atender &&
    (usuario.rol === 'administrador' ||
      (usuario.rol === 'agente_n2' &&
        Boolean(usuario.id) &&
        problema?.asignado_a_id === usuario.id))
  return {
    crear: escalar && agente,
    gestionar,
    vincular: escalar && agente,
    tomar:
      atender &&
      usuario.rol === 'agente_n2' &&
      Boolean(usuario.id) &&
      problema?.asignado_a_id === '',
    asignar: usuario.rol === 'administrador' && usuario.permisos.includes('empresa:configurar'),
  }
}
