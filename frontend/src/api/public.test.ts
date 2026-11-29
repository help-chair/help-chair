import { ApiError } from './client'
import {
  checkSubdomain,
  getCompanyStatus,
  lookupCompany,
  registerCompany,
  verifyCompany,
} from './public'

// Los cuerpos siguen contracts/gateway/openapi.yaml (nombres de propiedades en inglés).

afterEach(() => vi.restoreAllMocks())

const json = (body: unknown, status = 200, headers?: Record<string, string>) =>
  new Response(JSON.stringify(body), { status, headers })

describe('API pública de registro', () => {
  it('consulta la disponibilidad con ruta relativa', async () => {
    const spy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(json({ available: true }))
    await expect(checkSubdomain('empresa15')).resolves.toEqual({ available: true })
    expect(spy.mock.calls[0][0]).toBe('/api/public/v1/subdomains/empresa15/availability')
  })

  it('envía el alta por POST con el esquema del contrato', async () => {
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(
        json(
          { id: 'x', subdomain: 'acme', status: 'pending_verification', tracking_token: 't' },
          202,
        ),
      )
    await registerCompany({
      company: { name: 'Acme', subdomain: 'acme', size: '11-50', country: 'MX' },
      admin: { name: 'Ana', email: 'ana@acme.com' },
      accepts_terms: true,
    })
    const [url, init] = spy.mock.calls[0]
    expect(url).toBe('/api/public/v1/companies')
    expect(init?.method).toBe('POST')
    expect(JSON.parse(init?.body as string)).toEqual({
      company: { name: 'Acme', subdomain: 'acme', size: '11-50', country: 'MX' },
      admin: { name: 'Ana', email: 'ana@acme.com' },
      accepts_terms: true,
    })
  })

  it('verifica el correo con POST (no GET) y sin JWT', async () => {
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(json({ id: 'x', subdomain: 'acme', status: 'provisioning' }))
    await verifyCompany('tok')
    const init = spy.mock.calls[0][1]
    expect(init?.method).toBe('POST')
    expect(JSON.parse(init?.body as string)).toEqual({ token: 'tok' })
    expect((init?.headers as Record<string, string>).Authorization).toBeUndefined()
  })

  it('manda el token de seguimiento en el encabezado', async () => {
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(json({ id: 'x', subdomain: 'acme', status: 'active' }))
    await getCompanyStatus('x', 'seg')
    expect((spy.mock.calls[0][1]?.headers as Record<string, string>)['X-Tracking-Token']).toBe(
      'seg',
    )
  })

  it('busca la empresa por correo con `email`', async () => {
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(json({ subdomain: 'acme', url: 'https://acme.help-chair.com' }))
    await expect(lookupCompany('ana@acme.com')).resolves.toEqual({
      subdomain: 'acme',
      url: 'https://acme.help-chair.com',
    })
    expect(JSON.parse(spy.mock.calls[0][1]?.body as string)).toEqual({ email: 'ana@acme.com' })
  })

  it('traduce el error del gateway ({code, detail, fields}) a ApiError', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      json(
        {
          code: 'invalid_data',
          detail: 'Datos inválidos',
          fields: { 'admin.email': 'Correo no válido' },
        },
        422,
      ),
    )
    await expect(
      registerCompany({
        company: { name: 'Acme', subdomain: 'acme' },
        admin: { name: 'Ana', email: 'x' },
        accepts_terms: true,
      }),
    ).rejects.toMatchObject({
      status: 422,
      code: 'invalid_data',
      message: 'Datos inválidos',
      fields: { 'admin.email': 'Correo no válido' },
    })
  })

  it('expone el Retry-After de un 429', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      json({ code: 'too_many_requests', detail: 'Espera' }, 429, { 'Retry-After': '120' }),
    )
    const error = await checkSubdomain('acme').catch((e: unknown) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).retryAfter).toBe(120)
  })
})
