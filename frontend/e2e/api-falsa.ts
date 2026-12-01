import type { Page, Route } from '@playwright/test'

/**
 * API simulada para correr el camino feliz en local, sin backends (modo sin `E2E_BASE_URL`).
 * Responde dentro del navegador con `page.route`, con la forma de los contratos:
 * contracts/access (login), contracts/events (lista) y contracts/incidents (alta, lista y cambios,
 * con las transiciones de estado de services/incidents/incidents/models.py).
 * Contra el ambiente de testing NO se usa: ahí responden los servicios reales.
 */

export const USUARIO_LOCAL = {
  correo: 'agente.e2e@empresa-demo.test',
  password: 'clave-e2e-solo-local',
}

type Estado =
  | 'nuevo'
  | 'asignado'
  | 'en_proceso'
  | 'en_espera'
  | 'resuelto'
  | 'cerrado'
  | 'rechazado'
  | 'cancelado'
  | 'reabierto'

interface Incidente {
  id: number
  code: string
  title: string
  description: string
  impact: 'alto' | 'medio' | 'bajo'
  urgency: 'alta' | 'media' | 'baja'
  priority: 'P1' | 'P2' | 'P3' | 'P4'
  status: Estado
  reported_by: string
  assigned_to: string
  assignment_group: string
  affected_service: string
  sla_due_at: string | null
  created_at: string
  updated_at: string
  resolved_at: string | null
  closed_at: string | null
}

const TRANSICIONES: Record<Estado, Estado[]> = {
  nuevo: ['asignado', 'rechazado', 'cancelado'],
  asignado: ['en_proceso', 'en_espera', 'rechazado', 'cancelado'],
  en_proceso: ['en_espera', 'resuelto', 'cancelado'],
  en_espera: ['en_proceso', 'cancelado'],
  resuelto: ['cerrado', 'reabierto'],
  reabierto: ['asignado', 'en_proceso'],
  cerrado: [],
  rechazado: [],
  cancelado: [],
}

const PESO = { alto: 0, medio: 1, bajo: 2, alta: 0, media: 1, baja: 2 } as const

function prioridad(impact: Incidente['impact'], urgency: Incidente['urgency']) {
  return (['P1', 'P2', 'P3', 'P4', 'P4'] as const)[PESO[impact] + PESO[urgency]]
}

function json(route: Route, cuerpo: unknown, status = 200) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(cuerpo) })
}

/** Instala la API simulada en la página. El estado vive mientras dure la prueba. */
export async function usarApiFalsa(page: Page) {
  const incidentes: Incidente[] = []
  let siguienteId = 1

  // Solo rutas que EMPIEZAN con /api/: Vite también sirve módulos como /src/api/client.ts.
  await page.route(
    (url) => url.pathname.startsWith('/api/'),
    async (route) => {
      const request = route.request()
      const metodo = request.method()
      const ruta = new URL(request.url()).pathname
      const cuerpo = request.postDataJSON() as Record<string, unknown> | null

      // --- Accesos ---
      if (metodo === 'POST' && ruta === '/api/access/v1/login') {
        if (
          cuerpo?.correo !== USUARIO_LOCAL.correo ||
          cuerpo?.password !== USUARIO_LOCAL.password
        ) {
          return json(
            route,
            { codigo: 'credenciales_invalidas', detalle: 'Correo o contraseña incorrectos.' },
            401,
          )
        }
        return json(route, {
          acceso: 'jwt-e2e',
          refresco: 'refresco-e2e',
          token_tipo: 'Bearer',
          expira_en: 900,
          usuario: {
            id: 'usr-e2e',
            nombre: 'Agente E2E',
            correo: USUARIO_LOCAL.correo,
            rol: 'agente_n2',
            estado: 'activo',
            permisos: ['tickets:ver', 'tickets:atender', 'tickets:escalar'],
            onboarding_completed: true,
          },
        })
      }
      if (metodo === 'POST' && ruta === '/api/access/v1/logout') {
        return route.fulfill({ status: 204 })
      }

      // --- Eventos (feed del dashboard) ---
      if (metodo === 'GET' && ruta === '/api/events/v1/events') {
        return json(route, { count: 0, next: null, previous: null, results: [] })
      }

      // --- Incidencias ---
      if (ruta === '/api/incidents/v1/incidents/') {
        if (metodo === 'GET') {
          return json(route, {
            count: incidentes.length,
            next: null,
            previous: null,
            results: incidentes,
          })
        }
        if (metodo === 'POST' && cuerpo) {
          const ahora = new Date().toISOString()
          const impact = cuerpo.impact as Incidente['impact']
          const urgency = cuerpo.urgency as Incidente['urgency']
          const nuevo: Incidente = {
            id: siguienteId,
            code: `INC-${String(siguienteId).padStart(6, '0')}`,
            title: String(cuerpo.title ?? ''),
            description: String(cuerpo.description ?? ''),
            impact,
            urgency,
            priority: prioridad(impact, urgency),
            status: 'nuevo',
            reported_by: String(cuerpo.reported_by ?? ''),
            assigned_to: String(cuerpo.assigned_to ?? ''),
            assignment_group: String(cuerpo.assignment_group ?? ''),
            affected_service: String(cuerpo.affected_service ?? ''),
            sla_due_at: null,
            created_at: ahora,
            updated_at: ahora,
            resolved_at: null,
            closed_at: null,
          }
          siguienteId += 1
          incidentes.unshift(nuevo)
          return json(route, nuevo, 201)
        }
      }
      const detalle = /^\/api\/incidents\/v1\/incidents\/(\d+)\/$/.exec(ruta)
      const actual = detalle ? incidentes.find((i) => i.id === Number(detalle[1])) : undefined
      if (metodo === 'PATCH' && actual && cuerpo) {
        const estado = cuerpo.status as Estado | undefined
        if (estado && estado !== actual.status) {
          if (!TRANSICIONES[actual.status].includes(estado)) {
            return json(
              route,
              { status: [`No se puede pasar de «${actual.status}» a «${estado}».`] },
              400,
            )
          }
          if (estado === 'asignado' && !(cuerpo.assigned_to ?? actual.assigned_to)) {
            return json(
              route,
              { assigned_to: ['Para pasar a «asignado» hace falta un agente.'] },
              400,
            )
          }
        }
        const ahora = new Date().toISOString()
        Object.assign(actual, cuerpo, {
          updated_at: ahora,
          ...(estado === 'resuelto' && { resolved_at: ahora }),
          ...(estado === 'cerrado' && { closed_at: ahora }),
        })
        return json(route, actual)
      }

      // Cualquier otra ruta: 404 con el formato de Django REST Framework.
      return json(route, { detail: 'No encontrado.' }, 404)
    },
  )
}
