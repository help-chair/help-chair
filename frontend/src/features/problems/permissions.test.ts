import { permisosProblemas, type SesionProblemas } from './permissions'
import type { Problema } from './types'

const problema = { asignado_a_id: 'n2' } as Problema
const scopes = ['tickets:ver', 'tickets:atender', 'tickets:escalar']
const resolver = [...scopes, 'tickets:resolver']

it.each(['agente_n1', 'agente_n2', 'administrador'] as const)(
  '%s crea y vincula con escalar, incluso problema ajeno',
  (rol) => {
    expect(permisosProblemas({ id: 'otro', rol, permisos: scopes }, problema)).toMatchObject({
      crear: true,
      vincular: true,
      gestionar: false,
    })
  },
)

it('ninguna etiqueta de rol concede resolución sin el permiso', () => {
  for (const rol of ['agente_n1', 'agente_n2', 'administrador'] as const) {
    expect(permisosProblemas({ id: 'n2', rol, permisos: scopes }, problema)).toMatchObject({
      gestionar: false,
      tomar: false,
      autoasignar: false,
    })
  }
})

it('resolver exige responsabilidad propia y permite tomar solo un problema libre', () => {
  const usuario: SesionProblemas = { id: 'n2', rol: 'agente_n1', permisos: resolver }
  expect(permisosProblemas(usuario, problema).gestionar).toBe(true)
  expect(permisosProblemas({ ...usuario, id: 'otro' }, problema).gestionar).toBe(false)
  expect(permisosProblemas(usuario, { asignado_a_id: '' } as Problema).tomar).toBe(true)
  expect(permisosProblemas(usuario, problema).tomar).toBe(false)
  expect(permisosProblemas({ ...usuario, id: '' }, problema).gestionar).toBe(false)
})

it('configurar permite asignar pero no sustituye los permisos técnicos', () => {
  const usuario: SesionProblemas = {
    id: 'admin',
    rol: 'administrador',
    permisos: ['empresa:configurar'],
  }
  expect(permisosProblemas(usuario, problema)).toMatchObject({ asignar: true, gestionar: false })
  expect(
    permisosProblemas({ ...usuario, permisos: [...resolver, 'empresa:configurar'] }, problema)
      .gestionar,
  ).toBe(true)
  expect(permisosProblemas({ ...usuario, permisos: ['usuarios:administrar'] }).asignar).toBe(false)
})
