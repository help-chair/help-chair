import { expect, test, type Locator, type Page } from '@playwright/test'
import { USUARIO_LOCAL, usarApiFalsa } from './api-falsa'

/**
 * Diseño responsivo (#157) en las resoluciones de la issue: móvil (375 px), tablet (768 px) y
 * escritorio (1280 px). Revisa el menú lateral, que nada desborde en horizontal, el modal
 * «Abrir ticket» y la lista de Incidencias (tarjetas o tabla).
 * Solo corre en local con la API simulada: contra testing no hace falta crear datos para esto.
 */

test.skip(Boolean(process.env.E2E_BASE_URL?.trim()), 'Solo en local, con la API simulada.')

const PANTALLAS = [
  { nombre: 'móvil', ancho: 375, alto: 812, escritorio: false },
  { nombre: 'tablet', ancho: 768, alto: 1024, escritorio: false },
  { nombre: 'escritorio', ancho: 1280, alto: 800, escritorio: true },
] as const

/** Ni la página ni el contenedor principal tienen scroll horizontal. */
async function sinDesbordeHorizontal(page: Page) {
  const anchos = await page.evaluate(() => {
    const main = document.querySelector('main')!
    return {
      pagina: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      main: main.scrollWidth - main.clientWidth,
    }
  })
  expect(anchos, 'nada debe desbordar en horizontal').toEqual({ pagina: 0, main: 0 })
}

/** El elemento se ve completo dentro de la ventana. */
async function dentroDeLaPantalla(page: Page, elemento: Locator, soloHorizontal = false) {
  const caja = await elemento.boundingBox()
  const { width, height } = page.viewportSize()!
  expect(caja, 'el elemento debe estar en la página').not.toBeNull()
  expect(caja!.x).toBeGreaterThanOrEqual(0)
  expect(caja!.x + caja!.width).toBeLessThanOrEqual(width + 1)
  if (soloHorizontal) return
  expect(caja!.y).toBeGreaterThanOrEqual(0)
  expect(caja!.y + caja!.height).toBeLessThanOrEqual(height + 1)
}

for (const pantalla of PANTALLAS) {
  test.describe(`${pantalla.nombre} (${pantalla.ancho} px)`, () => {
    test.use({ viewport: { width: pantalla.ancho, height: pantalla.alto } })

    test('menú, modal y lista de incidentes sin desbordar la pantalla', async ({ page }) => {
      await usarApiFalsa(page)
      await page.goto('/')
      await page.getByLabel(/^correo de trabajo/i).fill(USUARIO_LOCAL.correo)
      await page.getByLabel(/^contraseña/i).fill(USUARIO_LOCAL.password)
      await page.getByRole('button', { name: 'Entrar' }).click()

      const menu = page.getByRole('navigation', { name: 'Secciones del Service Desk' })
      const hamburguesa = page.getByRole('button', { name: 'Abrir menú' })
      await test.step('Menú lateral', async () => {
        if (pantalla.escritorio) {
          await expect(hamburguesa).toBeHidden()
          await expect(menu).toBeVisible()
        } else {
          await expect(hamburguesa).toBeVisible()
          await expect(menu).toBeHidden()
          await hamburguesa.click()
          await expect(page.getByRole('dialog', { name: 'Menú' })).toBeVisible()
          await expect(page.getByRole('button', { name: 'Cerrar menú' })).toBeFocused()
          // Escape cierra el panel y el foco vuelve a la hamburguesa (el contenido ya no es inert).
          await page.keyboard.press('Escape')
          await expect(menu).toBeHidden()
          await expect(hamburguesa).toBeFocused()
          await hamburguesa.click()
        }
        await menu.getByRole('button', { name: /incidencias/i }).click()
        if (!pantalla.escritorio) {
          await expect(menu).toBeHidden()
          await expect(hamburguesa).toBeFocused()
        }
        await expect(page.getByRole('heading', { name: 'Gestión de Incidentes' })).toBeVisible()
        await sinDesbordeHorizontal(page)
      })

      await test.step('Modal «Abrir ticket» completo en la pantalla', async () => {
        await page.getByRole('button', { name: 'Registrar el primer incidente' }).click()
        const dialogo = page.getByRole('dialog', { name: 'Abrir ticket' })
        await expect(dialogo).toBeVisible()
        await dentroDeLaPantalla(page, dialogo)
        await dialogo.getByLabel(/id del solicitante/i).fill('E2E-375')
        await dialogo.getByLabel(/nombre del solicitante/i).fill('Prueba responsiva')
        await dialogo.getByLabel(/descripción breve/i).fill('El proyector del aula 3 no enciende.')
        const crear = dialogo.getByRole('button', { name: 'Crear ticket' })
        await crear.scrollIntoViewIfNeeded()
        await dentroDeLaPantalla(page, crear)
        await crear.click()
        await expect(dialogo).toBeHidden()
        await sinDesbordeHorizontal(page)
      })

      await test.step(
        pantalla.escritorio ? 'Tabla con acciones a la vista' : 'Tarjetas',
        async () => {
          let escalar: Locator
          if (pantalla.escritorio) {
            await expect(page.getByRole('table')).toBeVisible()
            escalar = page
              .getByRole('row')
              .nth(1)
              .getByRole('button', { name: /^Escalar INC-/ })
          } else {
            await expect(page.getByRole('table')).toHaveCount(0)
            const tarjeta = page
              .getByRole('list', { name: 'Incidentes' })
              .getByRole('listitem')
              .first()
            await expect(tarjeta).toBeVisible()
            await dentroDeLaPantalla(page, tarjeta, true)
            escalar = tarjeta.getByRole('button', { name: /^Escalar INC-/ })
          }
          // En escritorio la columna «Acción» queda fija aunque la tabla tenga scroll horizontal.
          await dentroDeLaPantalla(page, escalar, true)
          await escalar.click()
          await expect(
            page.getByRole('status').filter({ hasText: /escaló a Nivel 2/ }),
          ).toBeVisible()
          await sinDesbordeHorizontal(page)
        },
      )
    })
  })
}
