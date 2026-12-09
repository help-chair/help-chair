import { expect, test, type Page } from '@playwright/test'
import { usarApiFalsa } from './api-falsa'
import { contraAmbiente, credenciales, iniciarSesion } from './sesion'

/**
 * Peticiones de servicio de punta a punta (#20):
 * registrar una petición del catálogo → comprobar que el servicio guardó el mismo servicio que
 * se eligió en pantalla → consultarla (Mis peticiones y Cola de atención) → dar seguimiento a su
 * estado (cancelarla con motivo) → comprobar que el servicio lo guardó.
 *
 * - Con `E2E_BASE_URL` corre contra services/requests desplegado. El usuario de `E2E_USER` debe
 *   tener `tickets:atender` para ver la Cola de atención. La petición se crea con un texto único
 *   `[E2E] …` y termina cancelada, así que no deja trabajo pendiente en testing.
 * - Sin `E2E_BASE_URL` corre en local con la API simulada de ./api-falsa.ts.
 */

test.beforeEach(async ({ page }) => {
  if (!contraAmbiente) await usarApiFalsa(page)
})

async function abrirPeticiones(page: Page) {
  const menu = page.getByRole('navigation', { name: 'Secciones del Service Desk' })
  await menu.getByRole('button', { name: /peticiones/i }).click()
  await expect(page.getByRole('heading', { name: '¿Qué necesitas hoy?' })).toBeVisible()
  // Las peticiones vienen del servicio: espera a que termine de cargar.
  await expect(page.getByText('Cargando peticiones…')).toBeHidden()
}

/**
 * Espera la respuesta de la API de Peticiones a `metodo` sobre `ruta`. Con `contiene`, solo la
 * que incluya ese texto (otras pantallas también listan peticiones, con otros filtros).
 */
function respuestaDe(page: Page, metodo: string, ruta: string, contiene?: string) {
  return page.waitForResponse(
    async (r) =>
      r.request().method() === metodo &&
      new URL(r.url()).pathname === ruta &&
      (!contiene || (await r.text()).includes(contiene)),
  )
}

function seccion(page: Page, nombre: RegExp) {
  return page
    .getByRole('navigation', { name: 'Secciones de Peticiones' })
    .getByRole('button', { name: nombre })
}

test('peticiones: registrar, consultar y dar seguimiento a su estado', async ({ page }) => {
  const { correo, password } = credenciales()
  // Texto único para encontrar la petición y reconocer los datos de prueba en testing.
  const descripcion = `[E2E] ${new Date().toISOString()} El monitor parpadea y necesito otro.`
  const tarjeta = page.getByRole('listitem').filter({ hasText: descripcion })
  let folio = ''
  let idPerifericos = 0

  await test.step('Login', async () => {
    await iniciarSesion(page, correo, password)
  })

  await test.step('Registrar una petición del catálogo', async () => {
    await abrirPeticiones(page)
    await page.getByRole('button', { name: 'Solicitar Periféricos' }).click()
    await page.getByLabel(/^nombre completo/i).fill('Prueba E2E')
    await page.getByLabel(/^departamento/i).selectOption('Sistemas')
    await page.getByLabel(/^periférico/i).selectOption('Monitor')
    await page.getByLabel(/^descripción o justificación/i).fill(descripcion)

    const alta = respuestaDe(page, 'POST', '/api/requests/v1/peticiones/')
    await page.getByRole('button', { name: /enviar petición/i }).click()

    // El id que se guardó debe ser el de «Periféricos» en el catálogo del backend (sus ids no
    // siguen el orden de la pantalla). Se consulta con el mismo token que usó la app.
    const respuesta = await alta
    const creada = (await respuesta.json()) as { servicio: number }
    const autorizacion = respuesta.request().headers()['authorization'] ?? ''
    const servicios = await page.evaluate(async (auth) => {
      const r = await fetch('/api/requests/v1/servicios/', {
        headers: auth ? { Authorization: auth } : {},
      })
      return (await r.json()) as { id: number; nombre: string }[]
    }, autorizacion)
    expect(
      servicios.find((s) => s.id === creada.servicio)?.nombre,
      'el servicio debe guardar el mismo servicio que se eligió en pantalla',
    ).toBe('Periféricos')
    idPerifericos = creada.servicio

    await expect(
      page.getByRole('status').filter({ hasText: '¡Listo! Tu petición fue enviada.' }),
    ).toBeVisible()
    await expect(tarjeta).toContainText('Periféricos')
    await expect(tarjeta).toContainText('Nueva')

    // El folio son los primeros 8 caracteres hexadecimales del UUID (`REQ-3F2A9C4E`).
    folio = /REQ-[0-9A-F]{8}/.exec((await tarjeta.textContent()) ?? '')?.[0] ?? ''
    expect(folio, 'la petición debe mostrar su folio').not.toBe('')
  })

  await test.step('Consultar la petición en la Cola de atención', async () => {
    await seccion(page, /cola de atención/i).click()
    await page.getByRole('searchbox', { name: 'Buscar en la cola' }).fill(folio)

    const fila = page.getByRole('row').filter({ hasText: folio })
    await expect(fila).toContainText('Periféricos')
    await expect(fila).toContainText('Nueva')
    await expect(page.getByText(/^1 petición/)).toBeVisible()
  })

  await test.step('Seguimiento: cancelarla con su motivo', async () => {
    await seccion(page, /mis peticiones/i).click()
    await tarjeta.getByRole('button', { name: `Cancelar petición ${folio}` }).click()

    const dialogo = page.getByRole('dialog', { name: 'Cancelar petición' })
    await dialogo.getByRole('radio', { name: 'La registré por error' }).check()
    await dialogo.getByLabel(/^detalles/i).fill('Prueba automática E2E')
    await dialogo.getByRole('button', { name: 'Cancelar petición' }).click()
    await expect(dialogo).toBeHidden()

    await expect(tarjeta).toContainText('Cancelada')
    await expect(tarjeta).toContainText('Motivo: La registré por error: Prueba automática E2E')
    await expect(tarjeta.getByRole('status')).toContainText('Cancelaste la petición')
    await expect(tarjeta.getByRole('button', { name: /cancelar petición/i })).toHaveCount(0)
  })

  await test.step('El estado quedó guardado en el servicio', async () => {
    // La sesión vive en memoria: se sale y se vuelve a entrar para releer desde la API.
    await page.getByRole('button', { name: /salir/i }).click()
    await expect(page.getByRole('button', { name: 'Entrar' })).toBeVisible()
    await iniciarSesion(page, correo, password)
    const lista = respuestaDe(page, 'GET', '/api/requests/v1/peticiones/', descripcion)
    await abrirPeticiones(page)
    await seccion(page, /mis peticiones/i).click()

    const guardadas = (await (await lista).json()) as {
      descripcion: string
      servicio: number
      estado: string
    }[]
    const guardada = guardadas.find((p) => p.descripcion === descripcion)
    expect(guardada?.servicio, 'sigue guardada con el servicio Periféricos').toBe(idPerifericos)
    expect(guardada?.estado).toBe('cancelado')

    await expect(tarjeta).toContainText(folio)
    await expect(tarjeta).toContainText('Cancelada')
    await expect(tarjeta).toContainText('Motivo: La registré por error')
  })
})
