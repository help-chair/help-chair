import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from './App'
import { apiGet } from '@/api/client'
import { getAccessToken, getRefreshToken } from '@/api/access'
import type { Permiso, RolId, Sesion } from '@/features/access/types'

const sesion: Sesion = {
  acceso: 'jwt-de-prueba',
  refresco: 'refresco-de-prueba',
  token_tipo: 'Bearer',
  expira_en: 900,
  usuario: {
    id: 'usr-1',
    nombre: 'Admin Help Desk',
    correo: 'admin@acme.com',
    rol: 'administrador',
    estado: 'activo',
    permisos: ['tickets:ver', 'empresa:configurar', 'usuarios:administrar'],
    onboarding_completed: true,
  },
}

function json(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

/** Simula el ancho de la ventana para `matchMedia` (jsdom no tiene media queries). */
function pantalla(ancho: number) {
  return (query: string) => ({
    matches: ancho >= Number(/min-width:\s*(\d+)px/.exec(query)?.[1] ?? 0),
    media: query,
    onchange: null,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
    addListener: () => undefined,
    removeListener: () => undefined,
    dispatchEvent: () => false,
  })
}

/** Permisos de cada rol tal como los devuelve Accesos. */
const PERMISOS: Record<RolId, Permiso[]> = {
  administrador: [
    'tickets:ver',
    'tickets:atender',
    'tickets:escalar',
    'empresa:configurar',
    'usuarios:administrar',
  ],
  agente_n2: ['tickets:ver', 'tickets:atender', 'tickets:escalar'],
  agente_n1: ['tickets:ver', 'tickets:atender', 'tickets:escalar'],
  usuario_final: ['tickets:ver'],
}

/** Accesos responde el login con el rol pedido; los demás servicios, con listas vacías. */
function backendConRol(rol: RolId) {
  const usuario = { ...sesion.usuario, id: `usr-${rol}`, rol, permisos: PERMISOS[rol] }
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    const url = String(input)
    if (url.startsWith('/api/access/v1/login')) return json({ ...sesion, usuario })
    if (url.startsWith('/api/access/')) return json({ resultados: [] })
    return json({ count: 0, next: null, previous: null, results: [] })
  })
}

/** Deja la aplicación con sesión iniciada. */
async function entrar() {
  const user = userEvent.setup()
  await user.type(screen.getByLabelText(/correo de trabajo/i), 'admin@acme.com')
  await user.type(screen.getByLabelText(/^contraseña/i), 'una-clave-muy-larga-1')
  await user.click(screen.getByRole('button', { name: /entrar/i }))
  return user
}

describe('App', () => {
  it('muestra el título del producto', () => {
    render(<App />)
    expect(screen.getByRole('heading', { name: /help chair/i })).toBeInTheDocument()
  })

  it('pide iniciar sesión antes de mostrar el Service Desk', () => {
    render(<App />)
    expect(screen.getByRole('heading', { name: /inicia sesión/i })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /dashboard principal/i })).not.toBeInTheDocument()
  })

  it('entra al Service Desk con el usuario de la sesión', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(json(sesion))
    render(<App />)
    await entrar()

    expect(await screen.findByRole('button', { name: /dashboard principal/i })).toBeInTheDocument()
    expect(screen.getByText('Admin Help Desk')).toBeInTheDocument()
    expect(screen.getByText('Administrador')).toBeInTheDocument()
  })

  it('abre el módulo de Accesos y permite cerrar sesión', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = String(input)
      if (url.startsWith('/api/access/v1/login')) return Promise.resolve(json(sesion))
      if (url.startsWith('/api/access/v1/roles')) return Promise.resolve(json({ resultados: [] }))
      return Promise.resolve(json({ resultados: [] }))
    })
    render(<App />)
    const user = await entrar()

    await user.click(await screen.findByRole('button', { name: 'Accesos' }))
    expect(
      screen.getByRole('heading', { name: /gestión de accesos \(access management\)/i }),
    ).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /salir/i }))
    expect(screen.getByRole('heading', { name: /inicia sesión/i })).toBeInTheDocument()
  })

  it('oculta del menú las secciones que el rol no puede ver', async () => {
    backendConRol('usuario_final')
    render(<App />)
    await entrar()

    const menu = within(await screen.findByRole('navigation', { name: /secciones/i }))
    expect(menu.getByRole('button', { name: /peticiones/i })).toBeInTheDocument()
    expect(menu.getByRole('button', { name: /base de conocimiento/i })).toBeInTheDocument()
    expect(menu.queryByRole('button', { name: 'Accesos' })).not.toBeInTheDocument()
    expect(menu.queryByRole('button', { name: /problemas/i })).not.toBeInTheDocument()
    expect(menu.queryByRole('button', { name: /gestión de eventos/i })).not.toBeInTheDocument()
  })

  it('permite al administrador acceder a la sección de peticiones', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = String(input)
      if (url.startsWith('/api/access/v1/login')) return Promise.resolve(json(sesion))
      return Promise.resolve(json({ resultados: [] }))
    })
    render(<App />)
    const user = await entrar()

    const menu = within(await screen.findByRole('navigation', { name: /secciones/i }))
    await user.click(menu.getByRole('button', { name: /peticiones/i }))
    expect(screen.queryByText(/no tienes permiso para ver solicitudes/i)).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: /gestión de peticiones/i })).toBeInTheDocument()
  })

  async function entrarComo(rol: RolId) {
    backendConRol(rol)
    render(<App />)
    return entrar()
  }

  it('si Accesos no responde, el login lo explica y no entra con datos simulados', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('Failed to fetch'))
    render(<App />)
    await entrar()

    expect(await screen.findByRole('alert')).toHaveTextContent(/no hay conexión con el servicio/i)
    expect(screen.getByRole('heading', { name: /inicia sesión/i })).toBeInTheDocument()
  })

  it('agente N1 ve su panel de primera línea, Eventos e Incidencias, Problemas, no Accesos', async () => {
    await entrarComo('agente_n1')
    const menu = within(await screen.findByRole('navigation', { name: /secciones/i }))

    expect(
      screen.getByRole('heading', { name: /portal unificado de gestión de servicios/i }),
    ).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: /panel de primera línea/i })).toBeInTheDocument()
    expect(menu.getByRole('button', { name: /gestión de eventos/i })).toBeInTheDocument()
    expect(menu.getByRole('button', { name: /incidencias/i })).toBeInTheDocument()
    expect(menu.getByRole('button', { name: /problemas/i })).toBeInTheDocument()
    expect(menu.queryByRole('button', { name: 'Accesos' })).not.toBeInTheDocument()
  })

  it('agente N2 ve el dashboard principal y su panel de área, no Accesos', async () => {
    await entrarComo('agente_n2')
    const menu = within(await screen.findByRole('navigation', { name: /secciones/i }))

    expect(
      screen.getByRole('heading', { name: /portal unificado de gestión de servicios/i }),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /catálogo de servicios/i })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: /panel de área operativa/i })).toBeInTheDocument()
    expect(menu.getByRole('button', { name: /problemas/i })).toBeInTheDocument()
    expect(menu.queryByRole('button', { name: 'Accesos' })).not.toBeInTheDocument()
  })

  it('lleva al asistente de configuración cuando el administrador tiene el onboarding pendiente', async () => {
    const usuario = { ...sesion.usuario, onboarding_completed: false }
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input)
      if (url.startsWith('/api/access/v1/login')) return json({ ...sesion, usuario })
      return json({ resultados: [] })
    })
    render(<App />)
    await entrar()

    expect(
      await screen.findByRole('heading', { name: /deja lista tu empresa en el service desk/i }),
    ).toBeInTheDocument()
    expect(screen.queryByRole('navigation', { name: /secciones/i })).not.toBeInTheDocument()
  })

  it('deja entrar al Service Desk si el administrador pospone la configuración', async () => {
    const usuario = { ...sesion.usuario, onboarding_completed: false }
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input)
      if (url.startsWith('/api/access/v1/login')) return json({ ...sesion, usuario })
      return json({ resultados: [] })
    })
    render(<App />)
    const user = await entrar()

    await user.click(await screen.findByRole('button', { name: /configurar después/i }))

    expect(await screen.findByRole('navigation', { name: /secciones/i })).toBeInTheDocument()
  })

  it('agente N2 abre Incidencias y ve la gestión, no el panel estático', async () => {
    const user = await entrarComo('agente_n2')
    const menu = within(await screen.findByRole('navigation', { name: /secciones/i }))

    await user.click(menu.getByRole('button', { name: /incidencias/i }))

    expect(
      await screen.findByRole('heading', { name: /gestión de incidentes/i }),
    ).toBeInTheDocument()
    expect(
      screen.queryByRole('heading', { name: /panel de área operativa/i }),
    ).not.toBeInTheDocument()
  })

  it('en móvil, la hamburguesa abre el menú; se cierra con Escape o al elegir una sección', async () => {
    vi.stubGlobal('matchMedia', pantalla(375))
    backendConRol('agente_n2')
    render(<App />)
    const user = await entrar()

    const abrir = await screen.findByRole('button', { name: 'Abrir menú' })
    expect(abrir).toHaveAttribute('aria-expanded', 'false')
    expect(
      within(document.querySelector('main')!).getByRole('heading', {
        level: 1,
        name: 'Help Chair',
      }),
    ).toBeInTheDocument()
    await user.click(abrir)

    expect(screen.getByRole('dialog', { name: 'Menú' })).toHaveAttribute('aria-modal', 'true')
    expect(abrir).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByRole('button', { name: 'Cerrar menú' })).toHaveFocus()
    expect(document.querySelector('main')).toHaveAttribute('inert')

    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog', { name: 'Menú' })).not.toBeInTheDocument()
    expect(abrir).toHaveFocus()
    expect(document.querySelector('main')).not.toHaveAttribute('inert')

    await user.click(abrir)
    const menu = screen.getByRole('dialog', { name: 'Menú' })
    await user.click(within(menu).getByRole('button', { name: /incidencias/i }))
    expect(screen.queryByRole('dialog', { name: 'Menú' })).not.toBeInTheDocument()
    expect(
      await screen.findByRole('heading', { name: /gestión de incidentes/i }),
    ).toBeInTheDocument()
  })

  it('en móvil, elegir «Configuración» (#420) también cierra el menú', async () => {
    vi.stubGlobal('matchMedia', pantalla(375))
    backendConRol('administrador')
    // La página de Configuración (Eventos) no es parte de esta prueba: su API responde con un
    // error y la página muestra su aviso en lugar de intentar dibujar datos vacíos.
    const responder = vi.mocked(globalThis.fetch).getMockImplementation()!
    vi.mocked(globalThis.fetch).mockImplementation(async (input, init) =>
      String(input).startsWith('/api/events/')
        ? json({ detail: 'No disponible' }, 503)
        : responder(input, init),
    )
    render(<App />)
    const user = await entrar()

    const abrir = await screen.findByRole('button', { name: 'Abrir menú' })
    await user.click(abrir)
    const menu = screen.getByRole('dialog', { name: 'Menú' })
    await user.click(within(menu).getByRole('button', { name: 'Configuración' }))

    expect(screen.queryByRole('dialog', { name: 'Menú' })).not.toBeInTheDocument()
    expect(abrir).toHaveAttribute('aria-expanded', 'false')
    expect(abrir).toHaveFocus()
    expect(document.querySelector('main')).not.toHaveAttribute('inert')
    expect(screen.getByRole('heading', { name: 'Configuración de la Empresa' })).toBeInTheDocument()
    const navegacion = within(screen.getByRole('navigation', { name: /secciones/i }))
    expect(navegacion.getByRole('button', { name: 'Configuración' })).toHaveAttribute(
      'aria-current',
      'page',
    )
  })

  it('en escritorio el menú es fijo: la hamburguesa no abre un panel', async () => {
    vi.stubGlobal('matchMedia', pantalla(1280))
    backendConRol('agente_n2')
    render(<App />)
    const user = await entrar()

    await user.click(await screen.findByRole('button', { name: 'Abrir menú' }))
    expect(screen.queryByRole('dialog', { name: 'Menú' })).not.toBeInTheDocument()
    expect(screen.getByRole('navigation', { name: /secciones/i })).toBeInTheDocument()
  })
})

describe('sesión renovada #255', () => {
  it('refresh actualiza rol/permisos de App y elimina artículos restringidos ya cargados', async () => {
    let renovado = false
    let intentos = 0
    let lecturas = 0
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input)
      if (url.endsWith('/login'))
        return json({ ...sesion, usuario: { ...sesion.usuario, permisos: PERMISOS.administrador } })
      if (url.endsWith('/refresh')) {
        renovado = true
        return json({
          ...sesion,
          acceso: 'nuevo-acceso',
          refresco: 'nuevo-refresco',
          usuario: {
            ...sesion.usuario,
            nombre: 'Cuenta actualizada',
            rol: 'usuario_final',
            permisos: PERMISOS.usuario_final,
          },
        })
      }
      if (url.startsWith('/api/knowledge/')) {
        lecturas++
        const results = renovado
          ? []
          : [
              {
                id: '5f0c1d9e-0001-4000-8000-000000000001',
                titulo: 'Contenido restringido',
                contenido: 'Solo soporte',
                categoria: null,
                estado: 'publicado',
                visibilidad: 'soporte',
                actualizado_en: '2026-11-20T10:00:00Z',
                publicado_en: '2026-11-20T10:00:00Z',
              },
            ]
        return json({ count: results.length, next: null, previous: null, results })
      }
      if (url === '/api/probe') return json({}, intentos++ === 0 ? 401 : 200)
      return json({ count: 0, next: null, previous: null, results: [] })
    })
    render(<App />)
    const user = await entrar()
    await user.click(
      within(await screen.findByRole('navigation', { name: /secciones/i })).getByRole('button', {
        name: /base de conocimiento/i,
      }),
    )
    expect(await screen.findByText('Contenido restringido')).toBeInTheDocument()
    await act(async () => {
      await apiGet('/api/probe')
    })
    await waitFor(() => expect(screen.queryByText('Contenido restringido')).not.toBeInTheDocument())
    expect(screen.getByText('Cuenta actualizada')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Problemas' })).not.toBeInTheDocument()
    expect(lecturas).toBe(2)
    expect(getAccessToken()).toBe('nuevo-acceso')
    expect(getRefreshToken()).toBe('nuevo-refresco')
  })

  it('refresh fallido limpia la sesión de App y vuelve al login', async () => {
    let renovaciones = 0
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input)
      if (url.endsWith('/login')) return json(sesion)
      if (url.endsWith('/refresh')) {
        renovaciones++
        return json({}, 401)
      }
      if (url === '/api/probe') return json({}, 401)
      return json({ count: 0, next: null, previous: null, results: [] })
    })
    render(<App />)
    await entrar()
    await screen.findByRole('navigation', { name: /secciones/i })
    expect(renovaciones).toBe(0)
    await act(async () => {
      await apiGet('/api/probe').catch(() => undefined)
    })
    expect(renovaciones).toBe(1)
    expect(screen.getByRole('heading', { name: /inicia sesión/i })).toBeInTheDocument()
    expect(getAccessToken()).toBeNull()
    expect(getRefreshToken()).toBeNull()
  })

  it('un refresh que termina después de salir no restaura la sesión', async () => {
    let completar!: (response: Response) => void
    let refrescando = false
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input)
      if (url.endsWith('/login')) return json(sesion)
      if (url.endsWith('/refresh')) {
        refrescando = true
        return new Promise<Response>((resolve) => {
          completar = resolve
        })
      }
      if (url.endsWith('/logout')) return new Response(null, { status: 204 })
      if (url === '/api/probe') return json({}, 401)
      return json({ count: 0, next: null, previous: null, results: [] })
    })
    render(<App />)
    const user = await entrar()
    await screen.findByRole('navigation', { name: /secciones/i })
    expect(refrescando).toBe(false)
    const peticion = apiGet('/api/probe').catch(() => undefined)
    await waitFor(() => expect(refrescando).toBe(true))
    await user.click(screen.getByRole('button', { name: /salir/i }))
    await act(async () => {
      completar(json(sesion))
      await peticion
    })
    expect(screen.getByRole('heading', { name: /inicia sesión/i })).toBeInTheDocument()
    expect(getAccessToken()).toBeNull()
    expect(getRefreshToken()).toBeNull()
  })
})
