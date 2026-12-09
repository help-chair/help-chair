import { apiPost, apiGet } from './client'
import {
  setAccessToken,
  setRefreshToken,
  getAccessToken,
  getRefreshToken,
  subscribeSession,
} from './access'
import type { Sesion } from '@/features/access/types'

function iniciar(id: string) {
  setAccessToken(`acceso-${id}`)
  setRefreshToken(`refresco-${id}`)
}
function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status })
}
afterEach(() => {
  vi.restoreAllMocks()
  setAccessToken(null)
  setRefreshToken(null)
})

it('401 tardío de POST de A después de entrar B no refresca, reenvía ni borra B', async () => {
  iniciar('A')
  let responder!: (response: Response) => void
  const fetch = vi.spyOn(globalThis, 'fetch').mockImplementation(
    () =>
      new Promise((resolve) => {
        responder = resolve
      }),
  )
  const peticion = apiPost('/api/problems/v1/problemas/', { titulo: 'Acción de A' }).catch(
    (error: unknown) => error,
  )
  setAccessToken(null)
  setRefreshToken(null)
  iniciar('B')
  responder(json({}, 401))
  await peticion
  expect(fetch).toHaveBeenCalledTimes(1)
  expect(getAccessToken()).toBe('acceso-B')
  expect(getRefreshToken()).toBe('refresco-B')
})

it.each([true, false])('refresh tardío de A (éxito=%s) no reemplaza ni borra B', async (exito) => {
  iniciar('A')
  let responder!: (response: Response) => void
  let inicio!: () => void
  const iniciado = new Promise<void>((resolve) => {
    inicio = resolve
  })
  const listener = vi.fn()
  const retirar = subscribeSession(listener)
  const fetch = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    if (String(input).endsWith('/refresh')) {
      inicio()
      return new Promise<Response>((resolve) => {
        responder = resolve
      })
    }
    return json({}, 401)
  })
  const peticion = apiGet('/api/probe').catch((error: unknown) => error)
  await iniciado
  iniciar('B')
  responder(
    json(exito ? { acceso: 'renovado-A', refresco: 'renovado-refresco-A' } : {}, exito ? 200 : 401),
  )
  await peticion
  expect(fetch).toHaveBeenCalledTimes(2)
  expect(getAccessToken()).toBe('acceso-B')
  expect(getRefreshToken()).toBe('refresco-B')
  expect(listener).not.toHaveBeenCalled()
  retirar()
})

it('dos 401 concurrentes comparten refresh y propagan usuario/rol/permisos completos', async () => {
  iniciar('A')
  const renovada = {
    acceso: 'renovado',
    refresco: 'refresco-nuevo',
    usuario: { id: 'A', rol: 'usuario_final', permisos: ['tickets:ver'] },
  } as Sesion
  let responder!: (response: Response) => void
  let inicio!: () => void
  const iniciado = new Promise<void>((resolve) => {
    inicio = resolve
  })
  const listener = vi.fn()
  const retirar = subscribeSession(listener)
  const fetch = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    if (String(input).endsWith('/refresh')) {
      inicio()
      return new Promise<Response>((resolve) => {
        responder = resolve
      })
    }
    const cabeceras = init?.headers as Record<string, string>
    return json({}, cabeceras.Authorization === 'Bearer renovado' ? 200 : 401)
  })
  const primera = apiGet('/api/primera')
  const segunda = apiGet('/api/segunda')
  await iniciado
  responder(json(renovada))
  await Promise.all([primera, segunda])
  expect(fetch.mock.calls.filter(([url]) => String(url).endsWith('/refresh'))).toHaveLength(1)
  expect(listener).toHaveBeenCalledExactlyOnceWith(renovada)
  retirar()
})
