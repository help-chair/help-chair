import { permisosProblemas, type SesionProblemas } from './permissions'
import type { Problema } from './types'

const problema = { asignado_a_id: 'n2' } as Problema
const scopes: SesionProblemas['permisos'] = ['tickets:ver', 'tickets:atender', 'tickets:escalar']

it.each(['agente_n1', 'agente_n2', 'administrador'] as const)(
  '%s crea y vincula con escalar, incluso problema ajeno',
  (rol) => {
    expect(
      permisosProblemas(
        { id: 'otro', rol, permisos: ['tickets:ver', 'tickets:escalar'] },
        problema,
      ),
    ).toMatchObject({ crear: true, vincular: true, gestionar: false })
    expect(
      permisosProblemas({ id: 'n2', rol, permisos: ['tickets:ver', 'tickets:atender'] }, problema),
    ).toMatchObject({ crear: false, vincular: false })
  },
)

it('los scopes iguales de N1 y N2 no permiten a N1 operar como N2', () => {
  expect(
    permisosProblemas({ id: 'n2', rol: 'agente_n1', permisos: scopes }, problema).gestionar,
  ).toBe(false)
  expect(
    permisosProblemas({ id: 'n2', rol: 'agente_n2', permisos: scopes }, problema).gestionar,
  ).toBe(true)
  expect(
    permisosProblemas({ id: '', rol: 'agente_n2', permisos: scopes }, {
      asignado_a_id: '',
    } as Problema).gestionar,
  ).toBe(false)
})
