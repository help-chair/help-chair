import { expect, test, type Page } from '@playwright/test'
import { usarApiFalsa } from './api-falsa'
import { contraAmbiente, credenciales, iniciarSesion } from './sesion'

/**
 * Camino feliz del Service Desk (#154):
 * Login → Dashboard → Crear incidente → Triage/asignación (escalar) → Resolución (cerrar).
 *
 * - Con `E2E_BASE_URL` corre contra el ambiente desplegado y sus servicios reales; necesita
 *   `E2E_USER` y `E2E_PASSWORD` de un agente (o administrador) con permiso `tickets:atender`.
 * - Sin `E2E_BASE_URL` corre en local con la API simulada de ./api-falsa.ts.
 */

test.beforeEach(async ({ page }) => {
  if (!contraAmbiente) await usarApiFalsa(page)
})

async function abrirIncidencias(page: Page) {
  const menu = page.getByRole('navigation', { name: 'Secciones del Service Desk' })
  await menu.getByRole('button', { name: /incidencias/i }).click()
  await expect(page.getByRole('heading', { name: 'Gestión de Incidentes' })).toBeVisible()
  // La lista viene del servicio: espera a que termine de cargar.
  await expect(page.getByText('Cargando incidentes…')).toBeHidden()
}

test('camino feliz: login, dashboard, crear incidente, escalarlo y cerrarlo', async ({ page }) => {
  const { correo, password } = credenciales()
  // Texto único para encontrar el incidente y reconocer los datos de prueba en testing.
  const descripcion = `[E2E] ${new Date().toISOString()} El proyector del aula 3 no enciende.`
  let codigo = ''

  await test.step('Login', async () => {
    await iniciarSesion(page, correo, password)
  })

  await test.step('Dashboard', async () => {
    await expect(
      page.getByRole('heading', { name: 'Portal Unificado de Gestión de Servicios' }),
    ).toBeVisible()
  })

  await test.step('Crear incidente', async () => {
    await abrirIncidencias(page)
    await page.getByRole('button', { name: 'Nuevo ticket' }).click()
    const dialogo = page.getByRole('dialog', { name: 'Abrir ticket' })
    await dialogo.getByLabel(/id del solicitante/i).fill('E2E-001')
    await dialogo.getByLabel(/nombre del solicitante/i).fill('Prueba E2E')
    await dialogo.getByLabel(/descripción breve/i).fill(descripcion)
    // Impacto alto + urgencia alta = P1: queda arriba de la lista del servicio.
    await dialogo.getByLabel('Urgencia').selectOption('alta')
    await dialogo.getByLabel('Impacto').selectOption('alto')
    await dialogo.getByRole('button', { name: 'Crear ticket' }).click()
    await expect(dialogo).toBeHidden()

    const aviso = page.getByRole('status').filter({ hasText: /Ticket \S+ creado/ })
    await expect(aviso).toBeVisible()
    codigo = /Ticket (\S+) creado/.exec((await aviso.textContent()) ?? '')?.[1] ?? ''
    expect(codigo, 'el servicio debe asignar un código al incidente').not.toBe('')
    await expect(page.getByRole('row').filter({ hasText: descripcion })).toContainText('Nuevo')
  })

  const fila = page.getByRole('row').filter({ hasText: descripcion })

  await test.step('Triage y asignación: escalar a Nivel 2', async () => {
    await fila.getByRole('button', { name: `Escalar ${codigo}` }).click()
    await expect(fila).toContainText('Nivel 2')
    await expect(
      page.getByRole('status').filter({ hasText: `${codigo} escaló a Nivel 2` }),
    ).toBeVisible()
  })

  await test.step('Resolución: cerrar el incidente', async () => {
    await fila.getByRole('button', { name: `Cerrar ${codigo}` }).click()
    await expect(fila).toContainText('Cerrado')
    await expect(
      page.getByRole('status').filter({ hasText: `${codigo} quedó cerrado` }),
    ).toBeVisible()
  })

  await test.step('Los cambios quedaron guardados en el servicio', async () => {
    // La sesión vive en memoria: se sale y se vuelve a entrar para releer desde la API.
    await page.getByRole('button', { name: /salir/i }).click()
    await expect(page.getByRole('button', { name: 'Entrar' })).toBeVisible()
    await iniciarSesion(page, correo, password)
    await abrirIncidencias(page)
    await expect(fila).toContainText('Cerrado')
    await expect(fila).toContainText('Nivel 2')
  })
})

test('el login rechaza credenciales incorrectas', async ({ page }) => {
  // Correo inexistente: así no se suman intentos fallidos a la cuenta real de pruebas.
  await page.goto('/')
  await page.getByLabel(/^correo de trabajo/i).fill(`no-existe-${Date.now()}@example.com`)
  await page.getByLabel(/^contraseña/i).fill('una-clave-que-no-sirve')
  await page.getByRole('button', { name: 'Entrar' }).click()

  await expect(page.getByRole('alert')).toContainText(/correo o contraseña incorrectos/i)
  await expect(page.getByRole('navigation', { name: 'Secciones del Service Desk' })).toBeHidden()
})
