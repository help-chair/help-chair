import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

/**
 * Aislamiento entre empresas (#356): un usuario de la empresa A no ve nada de la empresa B,
 * ni por la interfaz ni por la API.
 *
 * Solo corre contra un ambiente desplegado con dos empresas:
 * - `E2E_BASE_URL`: Service Desk de la empresa A, con `E2E_USER` y `E2E_PASSWORD` de un usuario de A.
 * - `E2E_OTRA_EMPRESA_URL`: Service Desk de la empresa B (otro subdominio, otro stack).
 * Sin las dos se omite: en local hay un solo stack y la API simulada no demostraría nada.
 *
 * Cada intento cruzado debe terminar en 401, 403 o sin respuesta. Un 2xx es una fuga. Cualquier
 * otra respuesta (404, 5xx, redirección) no demuestra el aislamiento y también falla, para que
 * alguien la revise.
 */

const urlA = process.env.E2E_BASE_URL?.trim() ?? ''
const urlB = process.env.E2E_OTRA_EMPRESA_URL?.trim() ?? ''

test.skip(!urlA || !urlB, 'Necesita E2E_BASE_URL y E2E_OTRA_EMPRESA_URL (dos empresas desplegadas)')

/** Rutas de lectura de cada servicio, como las publica el ingress del stack. */
const RUTAS = [
  '/api/access/v1/me',
  '/api/access/v1/usuarios',
  '/api/events/v1/events',
  '/api/incidents/v1/incidents/',
  '/api/problems/v1/problemas/',
  '/api/knowledge/v1/articulos/',
  '/api/requests/v1/peticiones/',
  '/api/requests/v1/servicios/',
]

interface Intento {
  ruta: string
  estado: number | 'sin respuesta'
  aislada: boolean
  detalle?: string
}

function credencialesDeA() {
  const correo = process.env.E2E_USER
  const password = process.env.E2E_PASSWORD
  if (!correo || !password) {
    throw new Error('Define E2E_USER y E2E_PASSWORD con un usuario de la empresa A.')
  }
  return { correo, password }
}

function en(base: string, ruta: string) {
  return new URL(ruta, base).toString()
}

function menu(page: Page) {
  return page.getByRole('navigation', { name: 'Secciones del Service Desk' })
}

async function llenarLogin(page: Page, correo: string, password: string) {
  await page.getByLabel(/^correo de trabajo/i).fill(correo)
  await page.getByLabel(/^contraseña/i).fill(password)
  await page.getByRole('button', { name: 'Entrar' }).click()
}

/** Entra al Service Desk de `base`; si aparece el asistente inicial, lo deja para después. */
async function entrar(page: Page, base: string, correo: string, password: string) {
  await page.goto(base)
  await llenarLogin(page, correo, password)
  const configurarDespues = page.getByRole('button', { name: 'Configurar después' })
  await expect(menu(page).or(configurarDespues)).toBeVisible()
  if (await configurarDespues.isVisible()) await configurarDespues.click()
  await expect(menu(page)).toBeVisible()
}

async function tokenDeA(request: APIRequestContext) {
  const respuesta = await request.post(en(urlA, '/api/access/v1/login'), {
    data: credencialesDeA(),
  })
  expect(respuesta.status(), 'El usuario de A debe poder entrar en A').toBe(200)
  const { acceso } = (await respuesta.json()) as { acceso?: string }
  expect(acceso, 'Accesos de A debe entregar un token').toBeTruthy()
  return acceso as string
}

async function intentarEnB(request: APIRequestContext, ruta: string, token: string) {
  const url = en(urlB, ruta)
  try {
    const respuesta = await request.get(url, {
      headers: { Authorization: `Bearer ${token}` },
      maxRedirects: 0,
      failOnStatusCode: false,
      timeout: 15_000,
    })
    const estado = respuesta.status()
    return { ruta, estado, aislada: estado === 401 || estado === 403 } satisfies Intento
  } catch (error) {
    // Sin conexión o sin respuesta a tiempo: B no entregó nada.
    const detalle = error instanceof Error ? error.message.split('\n')[0] : String(error)
    return { ruta, estado: 'sin respuesta', aislada: true, detalle } satisfies Intento
  }
}

test('API: el token de la empresa A no abre nada en la empresa B', async ({
  request,
}, testInfo) => {
  const token = await test.step('Entrar en A por la API', () => tokenDeA(request))

  await test.step('Control: el mismo token sí funciona en A', async () => {
    const respuesta = await request.get(en(urlA, '/api/access/v1/me'), {
      headers: { Authorization: `Bearer ${token}` },
      failOnStatusCode: false,
    })
    // Sin este control, un 401 en B podría ser solo un token inválido.
    expect(respuesta.status(), 'El token de A debe servir en A').toBe(200)
  })

  const intentos = await test.step('Usar el token de A en cada servicio de B', async () => {
    const lista: Intento[] = []
    for (const ruta of RUTAS) lista.push(await intentarEnB(request, ruta, token))
    return lista
  })

  await testInfo.attach('aislamiento-api.json', {
    body: JSON.stringify({ empresaA: urlA, empresaB: urlB, intentos }, null, 2),
    contentType: 'application/json',
  })

  const fallas = intentos.filter((i) => !i.aislada)
  expect(
    fallas,
    `Rutas de B que no rechazaron el token de A:\n${fallas.map((f) => `  ${f.ruta} → ${f.estado}`).join('\n')}`,
  ).toEqual([])
})

test('interfaz: la sesión de A no sirve en B y su cuenta no entra en B', async ({ page }) => {
  const { correo, password } = credencialesDeA()

  await test.step('Entrar en A', () => entrar(page, urlA, correo, password))

  await test.step('Abrir B en el mismo navegador', async () => {
    await page.goto(urlB)
    await expect(page.getByRole('heading', { name: 'Inicia sesión' })).toBeVisible()
    await expect(menu(page)).toBeHidden()
  })

  await test.step('Entrar en B con la cuenta de A', async () => {
    const login = page.waitForResponse(
      (r) => r.request().method() === 'POST' && r.url().endsWith('/api/access/v1/login'),
    )
    await llenarLogin(page, correo, password)
    const estado = (await login).status()
    expect([401, 403], `Accesos de B respondió ${estado} al login de un usuario de A`).toContain(
      estado,
    )
    await expect(page.getByRole('alert')).toBeVisible()
    await expect(menu(page)).toBeHidden()
  })
})
