import { expect, type Page } from '@playwright/test'
import { USUARIO_LOCAL } from './api-falsa'

/**
 * Sesión compartida por las pruebas E2E.
 * - Con `E2E_BASE_URL` se usan las credenciales reales de `E2E_USER` y `E2E_PASSWORD` (un agente o
 *   administrador con permiso `tickets:atender`).
 * - Sin `E2E_BASE_URL`, el usuario de la API simulada de ./api-falsa.ts.
 */
export const contraAmbiente = Boolean(process.env.E2E_BASE_URL?.trim())

export function credenciales() {
  if (!contraAmbiente) return USUARIO_LOCAL
  const correo = process.env.E2E_USER
  const password = process.env.E2E_PASSWORD
  if (!correo || !password) {
    throw new Error('Define E2E_USER y E2E_PASSWORD para correr las pruebas contra E2E_BASE_URL.')
  }
  return { correo, password }
}

/** Inicia sesión y, si aparece el asistente de configuración inicial, lo deja para después. */
export async function iniciarSesion(page: Page, correo: string, password: string) {
  await page.goto('/')
  await page.getByLabel(/^correo de trabajo/i).fill(correo)
  await page.getByLabel(/^contraseña/i).fill(password)
  await page.getByRole('button', { name: 'Entrar' }).click()

  const menu = page.getByRole('navigation', { name: 'Secciones del Service Desk' })
  const configurarDespues = page.getByRole('button', { name: 'Configurar después' })
  await expect(menu.or(configurarDespues)).toBeVisible()
  if (await configurarDespues.isVisible()) await configurarDespues.click()
  await expect(menu).toBeVisible()
  return menu
}
