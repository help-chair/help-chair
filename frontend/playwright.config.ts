import { defineConfig, devices } from '@playwright/test'

/**
 * Pruebas de extremo a extremo (E2E) con Playwright. Guía: e2e/README.md.
 *
 * - Contra un ambiente desplegado (lo que corre Jenkins): define `E2E_BASE_URL` con la URL del
 *   Service Desk de la empresa de pruebas (p. ej. http://empresa-demo.<IP>.sslip.io) y las
 *   credenciales en `E2E_USER` y `E2E_PASSWORD`.
 * - Local, sin backend: sin `E2E_BASE_URL` se levanta `vite` y la API se simula en el navegador
 *   con e2e/api-falsa.ts (misma forma que los contratos). `*.localhost` resuelve a 127.0.0.1, así
 *   que `empresa-demo.localhost` se comporta como el subdominio de una empresa.
 */
const baseURL = process.env.E2E_BASE_URL?.trim() || undefined
const ci = Boolean(process.env.CI)
const LOCAL_PORT = 5173

export default defineConfig({
  testDir: './e2e',
  outputDir: './test-results/e2e',
  // Un flujo completo contra servicios reales puede tardar; cada paso tiene su propio límite.
  timeout: 90_000,
  expect: { timeout: 15_000 },
  // Las pruebas comparten la empresa de testing: en serie para no pisarse.
  fullyParallel: false,
  workers: 1,
  forbidOnly: ci,
  retries: ci ? 1 : 0,
  reporter: [
    ['list'],
    ['html', { outputFolder: 'playwright-report', open: 'never' }],
    ['junit', { outputFile: 'test-results/e2e-junit.xml' }],
  ],
  use: {
    baseURL: baseURL ?? `http://empresa-demo.localhost:${LOCAL_PORT}`,
    // Evidencias solo cuando algo falla (criterio de aceptación de #154).
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
    trace: 'retain-on-failure',
    locale: 'es-MX',
    timezoneId: 'America/Mexico_City',
    actionTimeout: 15_000,
    navigationTimeout: 30_000,
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: baseURL
    ? undefined
    : {
        command: `npm run dev -- --port ${LOCAL_PORT} --strictPort`,
        url: `http://localhost:${LOCAL_PORT}`,
        reuseExistingServer: !ci,
        timeout: 120_000,
      },
})
