import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import ActivatePage, { LOGIN_REDIRECT_SECONDS } from './ActivatePage'

// `POST /api/access/v1/activate` (contracts/access): 204 si activa, 400 si el token o la
// contraseña no sirven. Política: de 12 a 128 caracteres.

const CLAVE = 'una-clave-muy-larga-1'

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
  window.history.pushState({}, '', '/')
})

async function capturar(password: string, confirmacion = password) {
  const user = userEvent.setup()
  await user.type(screen.getByLabelText(/^contraseña/i), password)
  await user.type(screen.getByLabelText(/^repite la contraseña/i), confirmacion)
  await user.click(screen.getByRole('button', { name: /activar cuenta/i }))
}

describe('ActivatePage', () => {
  it('avisa si falta el token', () => {
    render(<ActivatePage />)
    expect(screen.getByRole('alert')).toHaveTextContent(/incompleto/i)
  })

  it('quita el token de la URL al abrir la página', () => {
    window.history.pushState({}, '', '/activar?token=abc')
    render(<ActivatePage />)
    expect(window.location.search).toBe('')
    expect(screen.getByLabelText(/^contraseña/i)).toBeInTheDocument()
  })

  it('lee el fragmento, limpia la URL y conserva el token solo para activar', async () => {
    window.history.pushState({}, '', '/activar?token=anterior#token=nuevo')
    const spy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(null, { status: 204 }))
    render(<ActivatePage />)
    expect(window.location.search).toBe('')
    expect(window.location.hash).toBe('')

    await capturar(CLAVE)

    expect(JSON.parse(spy.mock.calls[0][1]?.body as string)).toEqual({
      token: 'nuevo',
      password: CLAVE,
    })
    expect(spy).toHaveBeenCalledTimes(1)
    expect(await screen.findByText(/tu cuenta quedó activa/i)).toBeInTheDocument()
  })

  it('valida la longitud mínima antes de llamar a la API', async () => {
    window.history.pushState({}, '', '/activar?token=abc')
    const spy = vi.spyOn(globalThis, 'fetch')
    render(<ActivatePage />)

    await capturar('corta')

    expect(screen.getByText('Usa de 12 a 128 caracteres.')).toBeInTheDocument()
    expect(spy).not.toHaveBeenCalled()
  })

  it('valida que las contraseñas coincidan antes de llamar a la API', async () => {
    window.history.pushState({}, '', '/activar?token=abc')
    const spy = vi.spyOn(globalThis, 'fetch')
    render(<ActivatePage />)

    await capturar(CLAVE, 'otra-distinta-1234')

    expect(screen.getByRole('alert')).toHaveTextContent(/no coinciden/i)
    expect(spy).not.toHaveBeenCalled()
  })

  it('marca en vivo los requisitos que se cumplen', async () => {
    window.history.pushState({}, '', '/activar?token=abc')
    render(<ActivatePage />)
    const reglas = screen.getByRole('list', { name: 'Requisitos' })
    expect(reglas).toHaveTextContent('De 12 a 128 caracteres (pendiente)')

    await userEvent.type(screen.getByLabelText(/^contraseña/i), CLAVE)

    expect(reglas).toHaveTextContent('De 12 a 128 caracteres (cumplido)')
  })

  it('activa la cuenta y lleva al inicio de sesión del subdominio', async () => {
    // Temporizadores falsos que también avanzan con el reloj real, para que userEvent funcione.
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'], shouldAdvanceTime: true })
    window.history.pushState({}, '', '/activar?token=abc')
    const spy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(null, { status: 204 }))
    render(<ActivatePage />)

    await capturar(CLAVE)

    expect(await screen.findByText(/tu cuenta quedó activa/i)).toBeInTheDocument()
    expect(JSON.parse(spy.mock.calls[0][1]?.body as string)).toEqual({
      token: 'abc',
      password: CLAVE,
    })
    expect(window.location.pathname).toBe('/activar')

    // Cada segundo se agenda tras renderizar: se avanza de uno en uno.
    for (let i = 0; i < LOGIN_REDIRECT_SECONDS; i++) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1000)
      })
    }
    expect(window.location.pathname).toBe('/')
  })

  it('explica cuando el enlace ya no sirve (400)', async () => {
    window.history.pushState({}, '', '/activar?token=viejo')
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          codigo: 'token_invalido',
          detalle: 'El enlace no es válido, ya se usó o expiró.',
        }),
        { status: 400 },
      ),
    )
    render(<ActivatePage />)

    await capturar(CLAVE)

    expect(await screen.findByRole('alert')).toHaveTextContent(/ya se usó o expiró.*enlace nuevo/i)
    expect(screen.getByRole('button', { name: /activar cuenta/i })).toBeEnabled()
  })

  it('muestra en el campo el error de política que devuelve Accesos', async () => {
    window.history.pushState({}, '', '/activar?token=abc')
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(
        JSON.stringify({
          codigo: 'datos_invalidos',
          detalle: 'Contraseña no válida.',
          campos: { password: 'La contraseña es demasiado común.' },
        }),
        { status: 400 },
      ),
    )
    render(<ActivatePage />)

    await capturar(CLAVE)

    expect(await screen.findByText('La contraseña es demasiado común.')).toBeInTheDocument()
    expect(screen.getByLabelText(/^contraseña/i)).toHaveAttribute('aria-invalid', 'true')
  })
})
