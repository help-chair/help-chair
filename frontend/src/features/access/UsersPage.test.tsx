import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { UsersPage } from './UsersPage'
import type { Departamento, Rol, Usuario, UsuarioActual } from './types'

const departamentos: Departamento[] = [
  { id: 'dep-1', nombre: 'Sistemas' },
  { id: 'dep-2', nombre: 'Ventas' },
  { id: 'dep-3', nombre: 'Finanzas' },
]

const roles: Rol[] = [
  {
    id: 'administrador',
    nombre: 'Administrador',
    descripcion: 'Configura la empresa y administra usuarios.',
    permisos: ['tickets:ver', 'empresa:configurar', 'usuarios:administrar'],
  },
  { id: 'agente_n2', nombre: 'Agente N2', permisos: ['tickets:ver', 'tickets:escalar'] },
  { id: 'agente_n1', nombre: 'Agente N1', permisos: ['tickets:ver', 'tickets:atender'] },
  { id: 'usuario_final', nombre: 'Usuario final', permisos: ['tickets:ver'] },
]

const admin: UsuarioActual = {
  id: 'usr-1',
  nombre: 'Admin Help Desk',
  correo: 'admin@acme.com',
  rol: 'administrador',
  estado: 'activo',
  permisos: ['tickets:ver', 'empresa:configurar', 'usuarios:administrar'],
  onboarding_completed: true,
}

const usuarioFinal: UsuarioActual = {
  ...admin,
  id: 'usr-9',
  nombre: 'Lucía Ponce',
  correo: 'lucia@acme.com',
  rol: 'usuario_final',
  permisos: ['tickets:ver'],
}

const daniela: Usuario = {
  id: 'usr-2',
  nombre: 'Daniela Ruiz',
  correo: 'daniela@acme.com',
  rol: 'agente_n1',
  departamento: 'Sistemas',
  estado: 'activo',
  ultimo_acceso: '2026-11-16T15:40:00.000Z',
}

const hugo: Usuario = {
  id: 'usr-3',
  nombre: 'Hugo Navarro',
  correo: 'hugo@acme.com',
  rol: 'usuario_final',
  departamento: 'Ventas',
  estado: 'bloqueado',
}

function json(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

/** Responde a cada ruta de Accesos; `extra` sobrescribe rutas concretas en una prueba. */
function mockAccesos(
  usuarios: Usuario[] = [daniela, hugo],
  extra: (url: string, init?: RequestInit) => Response | null = () => null,
) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation((input, init) => {
    const url = String(input)
    const personalizada = extra(url, init)
    if (personalizada) return Promise.resolve(personalizada)
    if (url.startsWith('/api/access/v1/roles')) return Promise.resolve(json({ resultados: roles }))
    if (url.startsWith('/api/access/v1/departamentos'))
      return Promise.resolve(json({ resultados: departamentos }))
    if (url.startsWith('/api/access/v1/usuarios'))
      return Promise.resolve(json({ resultados: usuarios }))
    return Promise.resolve(json({ codigo: 'no_encontrado', detalle: url }, 404))
  })
}

afterEach(() => vi.restoreAllMocks())

describe('UsersPage', () => {
  it('lista los usuarios que devuelve Accesos', async () => {
    mockAccesos()
    render(<UsersPage usuario={admin} />)

    expect(await screen.findByText('Daniela Ruiz')).toBeInTheDocument()
    expect(screen.getByText('hugo@acme.com')).toBeInTheDocument()
    expect(screen.getByText('Bloqueada')).toBeInTheDocument()
  })

  it('oculta las acciones a quien no tiene usuarios:administrar', async () => {
    mockAccesos()
    render(<UsersPage usuario={usuarioFinal} />)

    expect(await screen.findByText('Daniela Ruiz')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /invitar/i })).not.toBeInTheDocument()
    expect(screen.queryByLabelText(/rol de daniela ruiz/i)).not.toBeInTheDocument()
  })

  it('invita a un usuario y lo agrega a la lista', async () => {
    const nuevo: Usuario = {
      id: 'usr-4',
      nombre: 'Marco Estrada',
      correo: 'marco@acme.com',
      rol: 'agente_n2',
      estado: 'invitado',
    }
    const spy = mockAccesos([daniela, hugo], (url, init) =>
      url === '/api/access/v1/usuarios' && init?.method === 'POST' ? json(nuevo, 201) : null,
    )
    render(<UsersPage usuario={admin} />)
    await screen.findByText('Daniela Ruiz')

    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Nombre'), 'Marco Estrada')
    await user.type(screen.getByLabelText('Correo'), 'marco@acme.com')
    const selectorRol = screen.getByLabelText('Rol', { selector: '#invitar-rol' })
    await user.selectOptions(selectorRol, 'agente_n2')
    const selectorDepartamento = screen.getByLabelText('Departamento', {
      selector: '#invitar-departamento',
    })
    await user.selectOptions(selectorDepartamento, 'Finanzas')
    await user.click(screen.getByRole('button', { name: /invitar/i }))

    expect(await screen.findByRole('status')).toHaveTextContent('marco@acme.com')
    expect(screen.getByText('Marco Estrada')).toBeInTheDocument()

    const envio = spy.mock.calls.find(
      ([url, init]) => url === '/api/access/v1/usuarios' && init?.method === 'POST',
    )
    expect(JSON.parse(envio?.[1]?.body as string)).toEqual({
      nombre: 'Marco Estrada',
      correo: 'marco@acme.com',
      rol: 'agente_n2',
      departamento: 'Finanzas',
    })
  })

  it('reasigna el departamento de un usuario con PATCH', async () => {
    const spy = mockAccesos([daniela], (url, init) =>
      url === '/api/access/v1/usuarios/usr-2' && init?.method === 'PATCH'
        ? json({ ...daniela, departamento: 'Finanzas' })
        : null,
    )
    render(<UsersPage usuario={admin} />)

    const user = userEvent.setup()
    await user.selectOptions(
      await screen.findByLabelText(/departamento de daniela ruiz/i),
      'Finanzas',
    )

    expect(await screen.findByRole('status')).toHaveTextContent(/daniela ruiz quedó en finanzas/i)
    const envio = spy.mock.calls.find(([, init]) => init?.method === 'PATCH')
    expect(JSON.parse(envio?.[1]?.body as string)).toEqual({ departamento: 'Finanzas' })
  })

  it('cambia el rol de un usuario con PATCH', async () => {
    const spy = mockAccesos([daniela], (url, init) =>
      url === '/api/access/v1/usuarios/usr-2' && init?.method === 'PATCH'
        ? json({ ...daniela, rol: 'agente_n2' })
        : null,
    )
    render(<UsersPage usuario={admin} />)

    const user = userEvent.setup()
    await user.selectOptions(await screen.findByLabelText(/rol de daniela ruiz/i), 'agente_n2')

    expect(await screen.findByRole('status')).toHaveTextContent(/daniela ruiz ahora es agente n2/i)
    const envio = spy.mock.calls.find(([, init]) => init?.method === 'PATCH')
    expect(JSON.parse(envio?.[1]?.body as string)).toEqual({ rol: 'agente_n2' })
  })

  it('desbloquea una cuenta bloqueada por intentos fallidos', async () => {
    mockAccesos([hugo], (url, init) =>
      url === '/api/access/v1/usuarios/usr-3/desbloquear' && init?.method === 'POST'
        ? json({ ...hugo, estado: 'activo' })
        : null,
    )
    render(<UsersPage usuario={admin} />)

    await userEvent.click(await screen.findByRole('button', { name: /desbloquear/i }))

    expect(await screen.findByRole('status')).toHaveTextContent(/reactivada/i)
    const fila = screen.getByText('Hugo Navarro').closest('tr')!
    expect(within(fila).getByText('Activa')).toBeInTheDocument()
  })

  it('elimina una invitación pendiente tras confirmar y no ofrece eliminar cuentas activas', async () => {
    const pendiente: Usuario = {
      id: 'usr-5',
      nombre: 'Marco Estrada',
      correo: 'marco@acme.com',
      rol: 'agente_n2',
      estado: 'invitado',
    }
    const spy = mockAccesos([daniela, pendiente], (url, init) =>
      url === '/api/access/v1/usuarios/usr-5' && init?.method === 'DELETE'
        ? new Response(null, { status: 204 })
        : null,
    )
    render(<UsersPage usuario={admin} />)
    await screen.findByText('Marco Estrada')

    // Una cuenta activa solo se suspende: no tiene «Eliminar».
    expect(
      screen.queryByRole('button', { name: /eliminar la cuenta de daniela ruiz/i }),
    ).not.toBeInTheDocument()

    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: /eliminar la cuenta de marco estrada/i }))
    const dialogo = await screen.findByRole('dialog', { name: 'Eliminar cuenta' })
    await user.click(within(dialogo).getByRole('button', { name: 'Eliminar cuenta' }))

    expect(await screen.findByRole('status')).toHaveTextContent(
      /cuenta de marco estrada se eliminó/i,
    )
    expect(screen.queryByText('Marco Estrada')).not.toBeInTheDocument()
    expect(spy.mock.calls.some(([, init]) => init?.method === 'DELETE')).toBe(true)
  })

  it('no elimina nada si se cancela la confirmación', async () => {
    const suspendida: Usuario = { ...hugo, estado: 'suspendido' }
    const spy = mockAccesos([suspendida])
    render(<UsersPage usuario={admin} />)

    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: /eliminar la cuenta de hugo/i }))
    await user.click(
      within(await screen.findByRole('dialog', { name: 'Eliminar cuenta' })).getByRole('button', {
        name: 'Cancelar',
      }),
    )

    expect(screen.getByText('Hugo Navarro')).toBeInTheDocument()
    expect(spy.mock.calls.some(([, init]) => init?.method === 'DELETE')).toBe(false)
  })

  it('reenvía una invitación y muestra el enlace cuando el correo no pudo salir', async () => {
    const pendiente: Usuario = {
      id: 'usr-5',
      nombre: 'Marco Estrada',
      correo: 'marco@acme.com',
      rol: 'agente_n2',
      estado: 'invitado',
    }
    mockAccesos([pendiente], (url, init) =>
      url === '/api/access/v1/usuarios/usr-5/reenviar-invitacion' && init?.method === 'POST'
        ? json({
            ...pendiente,
            correo_enviado: false,
            enlace_activacion: 'https://acme.test/activar?token=abc',
          })
        : null,
    )
    render(<UsersPage usuario={admin} />)

    await userEvent.click(
      await screen.findByRole('button', { name: /reenviar la invitación a marco estrada/i }),
    )

    expect(await screen.findByText(/el correo no pudo enviarse/i)).toBeInTheDocument()
    expect(screen.getByText('https://acme.test/activar?token=abc')).toBeInTheDocument()
  })

  it('si el servicio rechaza la eliminación, lo avisa y conserva la cuenta', async () => {
    const suspendida: Usuario = { ...hugo, estado: 'suspendido' }
    mockAccesos([suspendida], (url, init) =>
      url === '/api/access/v1/usuarios/usr-3' && init?.method === 'DELETE'
        ? json(
            { codigo: 'eliminacion_no_permitida', detalle: 'Esta cuenta no se puede eliminar.' },
            409,
          )
        : null,
    )
    render(<UsersPage usuario={admin} />)

    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: /eliminar la cuenta de hugo/i }))
    await user.click(
      within(await screen.findByRole('dialog', { name: 'Eliminar cuenta' })).getByRole('button', {
        name: 'Eliminar cuenta',
      }),
    )

    expect(await screen.findByRole('alert')).toHaveTextContent(/no se puede eliminar/i)
    expect(screen.getByText('Hugo Navarro')).toBeInTheDocument()
  })

  it('sin conexión con Accesos muestra el error, sin datos simulados', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('Failed to fetch'))
    render(<UsersPage usuario={admin} />)

    expect(await screen.findByRole('alert')).toHaveTextContent(/no hay conexión con el servicio/i)
    expect(screen.queryByText('Admin Help Desk')).not.toBeInTheDocument()
  })

  it('propaga un 403 del microservicio', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      json({ codigo: 'permiso_denegado', detalle: 'Sin permiso' }, 403),
    )
    render(<UsersPage usuario={admin} />)

    expect(await screen.findByRole('alert')).toHaveTextContent(/no puede consultar/i)
  })

  it('muestra tarjetas en móvil/tablet (< 1024 px) en lugar de la tabla', async () => {
    vi.stubGlobal(
      'matchMedia',
      vi.fn().mockImplementation((query: string) => ({
        matches: false,
        media: query,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      })),
    )

    mockAccesos()

    render(<UsersPage usuario={admin} />)

    expect(
      await screen.findByRole('list', { name: 'Usuarios, roles y estado de su cuenta' }),
    ).toBeInTheDocument()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
    expect(screen.getByText('Daniela Ruiz')).toBeInTheDocument()

    vi.unstubAllGlobals()
  })
})
