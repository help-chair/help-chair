import { StrictMode } from 'react'
import { act, fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { tenantUrl } from '@/config/runtime'
import { navegador } from '@/lib/routing'
import PublicSite from './PublicSite'
import { LIMITE_APROVISIONAMIENTO_MS, POLL_ERROR_MS, POLL_MS, REDIRECT_SECONDS } from './StatusPage'
import { saveTrackingToken } from './tracking'

// Respuestas con la forma de contracts/gateway/openapi.yaml. En las pruebas BASE_DOMAIN es
// `localhost`, así que el subdominio de la empresa «acme» es acme.localhost.

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
  window.sessionStorage.clear()
  window.history.pushState({}, '', '/')
})

describe('PublicSite', () => {
  it('la landing ofrece registrar una empresa', () => {
    render(<PublicSite path="/" />)
    expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: /registrar mi empresa/i })[0]).toHaveAttribute(
      'href',
      '/registro',
    )
  })

  it('muestra 404 en rutas desconocidas', () => {
    render(<PublicSite path="/nada" />)
    expect(screen.getByText(/página no encontrada/i)).toBeInTheDocument()
  })
})

describe('/registro', () => {
  /** Gateway falso: disponibilidad libre y respuesta configurable para el alta. */
  function gateway(alta: Response) {
    return vi
      .spyOn(globalThis, 'fetch')
      .mockImplementation(async (input) =>
        String(input).includes('/availability') ? json({ available: true }) : alta,
      )
  }

  async function llenar(user: ReturnType<typeof userEvent.setup>) {
    await user.type(screen.getByLabelText(/^nombre de la empresa/i), 'Acme S.A.')
    await user.type(screen.getByLabelText(/^subdominio/i), 'acme')
    await user.type(screen.getByLabelText(/^tu nombre/i), 'Ana Ruiz')
    await user.type(screen.getByLabelText(/^tu correo/i), 'ana@acme.com')
    await user.click(screen.getByLabelText(/acepto los términos/i))
  }

  it('informa si el subdominio está disponible', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(json({ available: true }))
    render(<PublicSite path="/registro" />)
    await userEvent.type(screen.getByLabelText(/^subdominio/i), 'acme')
    expect(await screen.findByText('Disponible', {}, { timeout: 2000 })).toBeInTheDocument()
  })

  it('rechaza subdominios inválidos sin consultar a la API', async () => {
    const spy = vi.spyOn(globalThis, 'fetch')
    render(<PublicSite path="/registro" />)
    await userEvent.type(screen.getByLabelText(/^subdominio/i), 'a')
    expect(await screen.findByText(/usa 3 a 30 caracteres/i)).toBeInTheDocument()
    expect(spy).not.toHaveBeenCalled()
  })

  it('valida los campos obligatorios antes de enviar', async () => {
    const spy = vi.spyOn(globalThis, 'fetch')
    const user = userEvent.setup()
    render(<PublicSite path="/registro" />)

    await user.click(screen.getByRole('button', { name: 'Crear mi help desk' }))

    expect(screen.getByText('Escribe el nombre de la empresa.')).toBeInTheDocument()
    expect(screen.getByText('Escribe un correo válido.')).toBeInTheDocument()
    expect(screen.getByText(/acepta los términos/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/^nombre de la empresa/i)).toHaveFocus()
    expect(spy).not.toHaveBeenCalled()
  })

  it('envía el alta con el contrato, guarda el seguimiento y abre el progreso', async () => {
    const spy = gateway(
      json(
        { id: 'abc', subdomain: 'acme', status: 'pending_verification', tracking_token: 'seg' },
        202,
      ),
    )
    const user = userEvent.setup()
    render(<PublicSite path="/registro" />)
    await llenar(user)
    await screen.findByText('Disponible', {}, { timeout: 2000 })

    await user.click(screen.getByRole('button', { name: 'Crear mi help desk' }))

    await vi.waitFor(() => expect(window.location.pathname).toBe('/estado/abc'))
    const alta = spy.mock.calls.find(([url]) => String(url).endsWith('/companies'))!
    expect(JSON.parse(alta[1]?.body as string)).toEqual({
      company: { name: 'Acme S.A.', subdomain: 'acme' },
      admin: { name: 'Ana Ruiz', email: 'ana@acme.com' },
      accepts_terms: true,
    })
    expect(window.sessionStorage.getItem('hc-track:abc')).toBe('seg')
  })

  it('muestra en su campo los errores 422 del gateway', async () => {
    gateway(
      json(
        {
          code: 'invalid_data',
          detail: 'Revisa los datos.',
          fields: { 'admin.email': 'Ese dominio no acepta correo.' },
        },
        422,
      ),
    )
    const user = userEvent.setup()
    render(<PublicSite path="/registro" />)
    await llenar(user)
    await screen.findByText('Disponible', {}, { timeout: 2000 })

    await user.click(screen.getByRole('button', { name: 'Crear mi help desk' }))

    expect(await screen.findByText('Ese dominio no acepta correo.')).toBeInTheDocument()
    expect(screen.getByLabelText(/^tu correo/i)).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByRole('alert')).toHaveTextContent('Revisa los datos.')
  })

  it('si el subdominio se ocupó mientras tanto (409), lo marca en su campo', async () => {
    gateway(json({ code: 'taken_subdomain', detail: 'Ocupado' }, 409))
    const user = userEvent.setup()
    render(<PublicSite path="/registro" />)
    await llenar(user)
    await screen.findByText('Disponible', {}, { timeout: 2000 })

    await user.click(screen.getByRole('button', { name: 'Crear mi help desk' }))

    expect(await screen.findByText('Ese subdominio ya está en uso.')).toBeInTheDocument()
    expect(window.location.pathname).not.toMatch(/^\/estado/)
  })
})

describe('/verificar', () => {
  it('envía el token una sola vez (incluso con StrictMode) y lo quita de la URL', async () => {
    window.history.pushState({}, '', '/verificar?token=tok-1')
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(json({ id: 'abc', subdomain: 'acme', status: 'provisioning' }))
    render(
      <StrictMode>
        <PublicSite path="/verificar" />
      </StrictMode>,
    )

    expect(await screen.findByText(/correo verificado/i)).toBeInTheDocument()
    expect(screen.getByText('acme.localhost')).toBeInTheDocument()
    expect(spy).toHaveBeenCalledTimes(1)
    expect(JSON.parse(spy.mock.calls[0][1]?.body as string)).toEqual({ token: 'tok-1' })
    expect(window.location.search).toBe('')
  })

  it('en el navegador que hizo el registro, pasa directo al progreso', async () => {
    saveTrackingToken('abc', 'seg')
    window.history.pushState({}, '', '/verificar?token=tok-1')
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      json({ id: 'abc', subdomain: 'acme', status: 'provisioning' }),
    )
    render(<PublicSite path="/verificar" />)

    await vi.waitFor(() => expect(window.location.pathname).toBe('/estado/abc'))
  })

  it('explica cuando el enlace ya se usó o expiró', async () => {
    window.history.pushState({}, '', '/verificar?token=viejo')
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      json({ code: 'invalid_token', detail: 'Token inválido' }, 400),
    )
    render(<PublicSite path="/verificar" />)

    expect(await screen.findByRole('alert')).toHaveTextContent(/ya se usó o expiró/i)
    expect(screen.getByRole('link', { name: 'Volver al registro' })).toHaveAttribute(
      'href',
      '/registro',
    )
  })
})

describe('/estado/:id', () => {
  /** Avanza los temporizadores falsos y deja que React procese las respuestas. */
  async function avanzar(ms: number) {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ms)
    })
  }

  /** Cuenta regresiva: cada segundo se agenda tras renderizar, así que se avanza de uno en uno. */
  async function avanzarSegundos(segundos: number) {
    for (let i = 0; i < segundos; i++) await avanzar(1000)
  }

  function paso(nombre: RegExp) {
    return within(screen.getByRole('list', { name: 'Avance del registro' }))
      .getByText(nombre)
      .closest('li')!
  }

  it('sin token de seguimiento, orienta al usuario', () => {
    render(<PublicSite path="/estado/abc" />)
    expect(screen.getByRole('alert')).toHaveTextContent(/mismo navegador/i)
  })

  it('muestra el avance y consulta hasta que la empresa queda activa', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    saveTrackingToken('abc', 'seg')
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(json({ id: 'abc', subdomain: 'acme', status: 'provisioning' }))
      .mockResolvedValueOnce(
        json({ id: 'abc', subdomain: 'acme', status: 'active', url: 'http://acme.localhost' }),
      )
    render(<PublicSite path="/estado/abc" />)
    await avanzar(0)

    expect(paso(/correo verificado/i)).toHaveTextContent('(completado)')
    expect(paso(/creando tu help desk/i)).toHaveAttribute('aria-current', 'step')
    expect(screen.getByText(/estamos creando tu help desk/i)).toBeInTheDocument()
    expect((spy.mock.calls[0][1]?.headers as Record<string, string>)['X-Tracking-Token']).toBe(
      'seg',
    )

    await avanzar(POLL_MS)

    expect(paso(/listo para activar/i)).toHaveTextContent('(completado)')
    expect(screen.getByRole('link', { name: 'Entrar a mi help desk' })).toHaveAttribute(
      'href',
      'http://acme.localhost',
    )
    await avanzar(POLL_MS * 3)
    expect(spy).toHaveBeenCalledTimes(2) // `active` es final: ya no se consulta
  })

  it('con el plan B sin SMTP, redirige sola al enlace de activación del subdominio', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    saveTrackingToken('abc', 'seg')
    const abrir = vi.spyOn(navegador, 'abrir').mockImplementation(() => undefined)
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      json({
        id: 'abc',
        subdomain: 'acme',
        status: 'active',
        url: 'http://acme.localhost',
        activation_link: 'http://acme.localhost/activar?token=act',
      }),
    )
    render(<PublicSite path="/estado/abc" />)
    await avanzar(0)

    expect(screen.getByText(/activar tu cuenta en 5 s/i)).toBeInTheDocument()
    await avanzarSegundos(REDIRECT_SECONDS)

    expect(abrir).toHaveBeenCalledWith('http://acme.localhost/activar?token=act')
  })

  it('«Quedarme aquí» cancela la redirección', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    saveTrackingToken('abc', 'seg')
    const abrir = vi.spyOn(navegador, 'abrir').mockImplementation(() => undefined)
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      json({
        id: 'abc',
        subdomain: 'acme',
        status: 'active',
        activation_link: 'http://acme.localhost/activar?token=act',
      }),
    )
    render(<PublicSite path="/estado/abc" />)
    await avanzar(0)

    fireEvent.click(screen.getByRole('button', { name: 'Quedarme aquí' }))
    await avanzarSegundos(REDIRECT_SECONDS)

    expect(abrir).not.toHaveBeenCalled()
    expect(screen.getByRole('link', { name: 'Activar mi cuenta ahora' })).toBeInTheDocument()
  })

  it('no redirige a un dominio ajeno aunque la API lo devuelva', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    saveTrackingToken('abc', 'seg')
    const abrir = vi.spyOn(navegador, 'abrir').mockImplementation(() => undefined)
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      json({
        id: 'abc',
        subdomain: 'acme',
        status: 'active',
        url: 'https://phishing.example.com',
        activation_link: 'https://phishing.example.com/activar?token=act',
      }),
    )
    render(<PublicSite path="/estado/abc" />)
    await avanzarSegundos(REDIRECT_SECONDS)

    expect(abrir).not.toHaveBeenCalled()
    expect(screen.queryByRole('link', { name: /activar mi cuenta/i })).not.toBeInTheDocument()
  })

  it('si el servicio no responde, reintenta con espera creciente', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    saveTrackingToken('abc', 'seg')
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockRejectedValueOnce(new TypeError('Failed to fetch'))
      .mockResolvedValueOnce(json({ id: 'abc', subdomain: 'acme', status: 'pending_verification' }))
    render(<PublicSite path="/estado/abc" />)
    await avanzar(0)

    expect(screen.getByText(/reintentando en 6 s/i)).toBeInTheDocument()
    await avanzar(6000)

    expect(spy).toHaveBeenCalledTimes(2)
    expect(paso(/correo verificado/i)).toHaveAttribute('aria-current', 'step')
    expect(screen.queryByText(/reintentando/i)).not.toBeInTheDocument()
  })

  it('ante un 404 deja de consultar y ofrece registrarse de nuevo', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    saveTrackingToken('abc', 'seg')
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(json({ code: 'not_found', detail: 'No encontrado' }, 404))
    render(<PublicSite path="/estado/abc" />)
    await avanzar(POLL_MS * 4)

    const alerta = screen.getByRole('alert')
    expect(alerta).toHaveTextContent(/no encontramos este registro/i)
    expect(
      within(alerta.parentElement!).getByRole('link', { name: 'Registrar mi empresa' }),
    ).toHaveAttribute('href', '/registro')
    expect(spy).toHaveBeenCalledTimes(1)
  })

  it('si el alta falló, lo marca en el paso de creación', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    saveTrackingToken('abc', 'seg')
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      json({ id: 'abc', subdomain: 'acme', status: 'error' }),
    )
    render(<PublicSite path="/estado/abc" />)
    await avanzar(0)

    expect(paso(/creando tu help desk/i)).toHaveTextContent('(falló)')
    expect(screen.getByText(/algo salió mal/i)).toBeInTheDocument()
  })

  it('muestra la barra de avance, el estado y lo que incluye la creación del help desk', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    saveTrackingToken('abc', 'seg')
    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(json({ id: 'abc', subdomain: 'acme', status: 'provisioning' }))
      .mockResolvedValueOnce(
        json({ id: 'abc', subdomain: 'acme', status: 'active', url: 'http://acme.localhost' }),
      )
    render(<PublicSite path="/estado/abc" />)
    await avanzar(0)

    const barra = screen.getByRole('progressbar', { name: 'Avance del alta' })
    expect(barra).toHaveAttribute('aria-valuenow', '60')
    expect(barra).toHaveAttribute('aria-valuetext', 'Aprovisionando: 60 %')
    expect(screen.getByText('acme.localhost')).toBeInTheDocument()
    const subpasos = screen.getByRole('list', { name: 'Qué incluye este paso' })
    expect(within(subpasos).getByText('Bases de datos')).toBeInTheDocument()
    expect(within(subpasos).getByText('Servicios del help desk')).toBeInTheDocument()
    expect(within(subpasos).getByText('Cuenta del administrador inicial')).toBeInTheDocument()
    expect(subpasos).not.toHaveTextContent('(completado)')

    await avanzar(POLL_MS)

    expect(barra).toHaveAttribute('aria-valuenow', '100')
    expect(barra).toHaveAttribute('aria-valuetext', 'Listo: 100 %')
    expect(screen.getByRole('list', { name: 'Qué incluye este paso' })).toHaveTextContent(
      'Bases de datos (completado)',
    )
    expect(screen.queryByRole('button', { name: 'Consultar ahora' })).not.toBeInTheDocument()
  })

  it('avisa, con el folio, si el aprovisionamiento tarda más de lo normal', async () => {
    vi.useFakeTimers({
      toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval', 'Date'],
    })
    saveTrackingToken('abc', 'seg')
    vi.spyOn(globalThis, 'fetch').mockImplementation(() =>
      Promise.resolve(json({ id: 'abc', subdomain: 'acme', status: 'provisioning' })),
    )
    render(<PublicSite path="/estado/abc" />)
    await avanzar(0)
    expect(screen.queryByText(/tardando más de lo normal/i)).not.toBeInTheDocument()

    await avanzar(LIMITE_APROVISIONAMIENTO_MS + 15_000)

    expect(screen.getByText(/tardando más de lo normal/i)).toHaveTextContent('folio abc')
    expect(screen.getByText(/última actualización hace/i)).toBeInTheDocument()
  })

  it('si el alta falla, muestra el folio y sigue consultando hasta que Plataforma la reintenta', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    saveTrackingToken('abc', 'seg')
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } })
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(json({ id: 'abc', subdomain: 'acme', status: 'error' }))
      .mockResolvedValueOnce(json({ id: 'abc', subdomain: 'acme', status: 'provisioning' }))
    render(<PublicSite path="/estado/abc" />)
    await avanzar(0)

    const alerta = screen.getByRole('alert')
    expect(alerta).toHaveTextContent('Folio: abc')
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuetext', 'Error: 60 %')
    fireEvent.click(within(alerta).getByRole('button', { name: 'Copiar folio' }))
    await avanzar(0)
    expect(writeText).toHaveBeenCalledWith('abc')
    expect(within(alerta).getByRole('button', { name: 'Folio copiado' })).toBeInTheDocument()

    await avanzar(POLL_ERROR_MS)

    expect(spy).toHaveBeenCalledTimes(2)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(paso(/creando tu help desk/i)).toHaveAttribute('aria-current', 'step')
    Reflect.deleteProperty(navigator, 'clipboard')
  })

  it('«Consultar ahora» consulta de inmediato', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    saveTrackingToken('abc', 'seg')
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockImplementation(() =>
        Promise.resolve(json({ id: 'abc', subdomain: 'acme', status: 'pending_verification' })),
      )
    render(<PublicSite path="/estado/abc" />)
    await avanzar(0)
    expect(spy).toHaveBeenCalledTimes(1)

    fireEvent.click(screen.getByRole('button', { name: 'Consultar ahora' }))
    await avanzar(0)

    expect(spy).toHaveBeenCalledTimes(2)
  })

  it('marca el subpaso actual en tiempo real cuando el gateway informa provisioning_step (#158)', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    saveTrackingToken('abc', 'seg')
    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        json({
          id: 'abc',
          subdomain: 'acme',
          status: 'provisioning',
          provisioning_step: 'services',
        }),
      )
      .mockResolvedValueOnce(
        json({
          id: 'abc',
          subdomain: 'acme',
          status: 'error',
          provisioning_step: 'admin_user',
        }),
      )
    render(<PublicSite path="/estado/abc" />)
    await avanzar(0)

    const barra = screen.getByRole('progressbar', { name: 'Avance del alta' })
    expect(barra).toHaveAttribute('aria-valuenow', '65')
    const subpasos = screen.getByRole('list', { name: 'Qué incluye este paso' })
    expect(subpasos).toHaveTextContent('Bases de datos (completado)')
    expect(subpasos).toHaveTextContent('Servicios del help desk (en curso)')
    expect(subpasos).toHaveTextContent('Cuenta del administrador inicial (pendiente)')

    await avanzar(POLL_MS)

    const subpasosError = screen.getByRole('list', { name: 'Qué incluye este paso' })
    expect(subpasosError).toHaveTextContent('Bases de datos (completado)')
    expect(subpasosError).toHaveTextContent('Servicios del help desk (completado)')
    expect(subpasosError).toHaveTextContent('Cuenta del administrador inicial (falló)')
  })

  it('ante un 403 de token inválido deja de consultar igual que en 404', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    saveTrackingToken('abc', 'seg-invalido')
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(json({ code: 'forbidden', detail: 'Token inválido' }, 403))
    render(<PublicSite path="/estado/abc" />)
    await avanzar(POLL_MS * 3)

    expect(screen.getByRole('alert')).toHaveTextContent(/no encontramos este registro/i)
    expect(spy).toHaveBeenCalledTimes(1)
  })

  it('no consulta con la pestaña oculta y retoma al volver', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    saveTrackingToken('abc', 'seg')
    let visibilidad: DocumentVisibilityState = 'visible'
    Object.defineProperty(document, 'visibilityState', {
      configurable: true,
      get: () => visibilidad,
    })
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockImplementation(() =>
        Promise.resolve(json({ id: 'abc', subdomain: 'acme', status: 'provisioning' })),
      )
    render(<PublicSite path="/estado/abc" />)
    await avanzar(0)
    expect(spy).toHaveBeenCalledTimes(1)

    visibilidad = 'hidden'
    await avanzar(POLL_MS * 5)
    expect(spy).toHaveBeenCalledTimes(1)

    visibilidad = 'visible'
    fireEvent(document, new Event('visibilitychange'))
    await avanzar(0)
    expect(spy).toHaveBeenCalledTimes(2)
    Reflect.deleteProperty(document, 'visibilityState')
  })
})

describe('/entrar', () => {
  it('busca la empresa por correo y lleva a su subdominio', async () => {
    const abrir = vi.spyOn(navegador, 'abrir').mockImplementation(() => undefined)
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(json({ subdomain: 'acme', url: 'http://acme.localhost' }))
    const user = userEvent.setup()
    render(<PublicSite path="/entrar" />)

    await user.type(screen.getByLabelText('Correo'), 'ana@acme.com')
    await user.click(screen.getByRole('button', { name: 'Buscar mi empresa' }))

    await vi.waitFor(() => expect(abrir).toHaveBeenCalledWith('http://acme.localhost'))
    expect(JSON.parse(spy.mock.calls[0][1]?.body as string)).toEqual({ email: 'ana@acme.com' })
  })

  it('si la URL de la API no es del dominio, arma la del subdominio', async () => {
    const abrir = vi.spyOn(navegador, 'abrir').mockImplementation(() => undefined)
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      json({ subdomain: 'acme', url: 'https://otro.example.com' }),
    )
    const user = userEvent.setup()
    render(<PublicSite path="/entrar" />)

    await user.type(screen.getByLabelText('Correo'), 'ana@acme.com')
    await user.click(screen.getByRole('button', { name: 'Buscar mi empresa' }))

    await vi.waitFor(() => expect(abrir).toHaveBeenCalledWith(tenantUrl('acme')))
  })

  it('valida el subdominio escrito a mano', async () => {
    const abrir = vi.spyOn(navegador, 'abrir').mockImplementation(() => undefined)
    const user = userEvent.setup()
    render(<PublicSite path="/entrar" />)

    await user.type(screen.getByLabelText(/^subdominio/i), 'a')
    await user.click(screen.getByRole('button', { name: 'Ir a mi empresa' }))
    expect(screen.getByText(/usa 3 a 30 caracteres/i)).toBeInTheDocument()
    expect(abrir).not.toHaveBeenCalled()

    await user.clear(screen.getByLabelText(/^subdominio/i))
    await user.type(screen.getByLabelText(/^subdominio/i), 'acme')
    await user.click(screen.getByRole('button', { name: 'Ir a mi empresa' }))
    expect(abrir).toHaveBeenCalledWith(tenantUrl('acme'))
  })
})
