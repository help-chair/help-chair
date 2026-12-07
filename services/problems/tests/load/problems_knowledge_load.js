// Carga de las rutas de lectura y búsqueda de Problems y Knowledge (#268).
// Reporte y forma de correrlo: docs/reports/load-problems-knowledge.md
//
// Escenario, definido antes de correr (no son SLA ni umbrales aprobados):
// - Calentamiento: 2 usuarios por servicio durante 30 s. Sus peticiones llevan fase=calentamiento
//   y no cuentan en los resultados.
// - Carga: rampa de 0 a 25 usuarios por servicio (50 en total) en 1 min, 3 min sostenidos y 30 s
//   de bajada. Peticiones con fase=carga.
// - Cada usuario pide una ruta y espera 1 s antes de la siguiente, recorriendo las rutas en orden.
//
// Variables: AUTH_TOKEN (obligatoria; JWT de un stack de ensayo, nunca se imprime),
// PROBLEMS_URL, KNOWLEDGE_URL y SUMMARY_FILE (opcionales).
import http from 'k6/http'
import { check, sleep } from 'k6'
import exec from 'k6/execution'

const PROBLEMS_URL = __ENV.PROBLEMS_URL || 'http://127.0.0.1:8005/api/problems/v1'
const KNOWLEDGE_URL = __ENV.KNOWLEDGE_URL || 'http://127.0.0.1:8006/api/knowledge/v1'
const AUTH_TOKEN = __ENV.AUTH_TOKEN || ''
const SUMMARY_FILE = __ENV.SUMMARY_FILE || 'load-summary-problems-knowledge.json'
const TERMINOS = ['impresora', 'contraseña', 'correo', 'vpn', 'certificado', 'teléfono']

const RUTAS = {
  problems: [
    ['problemas_lista', () => `${PROBLEMS_URL}/problemas/`],
    ['problemas_filtro', () => `${PROBLEMS_URL}/problemas/?estado=en_analisis&prioridad=alta`],
    ['errores_lista', () => `${PROBLEMS_URL}/errores-conocidos/?activo=true`],
    ['errores_busqueda', (t) => `${PROBLEMS_URL}/errores-conocidos/?q=${encodeURIComponent(t)}`],
  ],
  knowledge: [
    ['articulos_lista', () => `${KNOWLEDGE_URL}/articulos/`],
    ['articulos_busqueda', (t) => `${KNOWLEDGE_URL}/articulos/?q=${encodeURIComponent(t)}`],
    ['soluciones', (t) => `${KNOWLEDGE_URL}/soluciones/?q=${encodeURIComponent(t)}`],
    ['articulos_categoria', () => `${KNOWLEDGE_URL}/articulos/?categoria=red`],
  ],
}
const NOMBRES = [...RUTAS.problems, ...RUTAS.knowledge].map(([nombre]) => nombre)

function escenarios(servicio) {
  return {
    [`calentamiento_${servicio}`]: {
      executor: 'constant-vus',
      vus: 2,
      duration: '30s',
      exec: servicio,
      tags: { fase: 'calentamiento' },
    },
    [`carga_${servicio}`]: {
      executor: 'ramping-vus',
      startTime: '30s',
      startVUs: 0,
      stages: [
        { duration: '1m', target: 25 },
        { duration: '3m', target: 25 },
        { duration: '30s', target: 0 },
      ],
      gracefulRampDown: '10s',
      exec: servicio,
      tags: { fase: 'carga' },
    },
  }
}

// Los thresholds solo sirven para que k6 desglose las métricas por ruta en la fase de carga:
// siempre se cumplen y no representan objetivos de servicio.
const thresholds = {
  'http_req_duration{fase:carga}': ['max>=0'],
  'http_req_failed{fase:carga}': ['rate>=0'],
  'checks{fase:carga}': ['rate>=0'],
  'http_reqs{fase:carga}': ['count>=0'],
}
for (const nombre of NOMBRES) {
  thresholds[`http_req_duration{fase:carga,ruta:${nombre}}`] = ['max>=0']
  thresholds[`http_req_failed{fase:carga,ruta:${nombre}}`] = ['rate>=0']
  thresholds[`http_reqs{fase:carga,ruta:${nombre}}`] = ['count>=0']
}

export const options = {
  scenarios: { ...escenarios('problems'), ...escenarios('knowledge') },
  summaryTrendStats: ['avg', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
  thresholds,
}

export function setup() {
  if (!AUTH_TOKEN) throw new Error('Falta AUTH_TOKEN (JWT de un stack de ensayo).')
}

function pedir(servicio) {
  const rutas = RUTAS[servicio]
  const vuelta = exec.vu.iterationInScenario
  const [nombre, url] = rutas[vuelta % rutas.length]
  const termino = TERMINOS[(exec.vu.idInTest + vuelta) % TERMINOS.length]
  const respuesta = http.get(url(termino), {
    headers: { Authorization: `Bearer ${AUTH_TOKEN}`, Accept: 'application/json' },
    tags: { ruta: nombre, servicio },
  })
  check(respuesta, {
    'responde 200': (r) => r.status === 200,
    'trae una página de resultados': (r) => {
      try {
        return Array.isArray(r.json('results'))
      } catch {
        return false
      }
    },
  })
  sleep(1)
}

export function problems() {
  pedir('problems')
}

export function knowledge() {
  pedir('knowledge')
}

function valor(metrica, campo) {
  const v = metrica && metrica.values && metrica.values[campo]
  return typeof v === 'number' ? Math.round(v * 100) / 100 : null
}

export function handleSummary(data) {
  const m = data.metrics
  const filas = NOMBRES.map((nombre) => {
    const d = m[`http_req_duration{fase:carga,ruta:${nombre}}`]
    const f = m[`http_req_failed{fase:carga,ruta:${nombre}}`]
    const n = m[`http_reqs{fase:carga,ruta:${nombre}}`]
    return {
      ruta: nombre,
      peticiones: n ? n.values.count : null,
      p50_ms: valor(d, 'med'),
      p95_ms: valor(d, 'p(95)'),
      p99_ms: valor(d, 'p(99)'),
      max_ms: valor(d, 'max'),
      errores: valor(f, 'rate'),
    }
  })
  const total = {
    peticiones_carga: m['http_reqs{fase:carga}'] ? m['http_reqs{fase:carga}'].values.count : null,
    rps_carga: m['http_reqs{fase:carga}'] ? valor(m['http_reqs{fase:carga}'], 'rate') : null,
    p95_ms: valor(m['http_req_duration{fase:carga}'], 'p(95)'),
    errores: valor(m['http_req_failed{fase:carga}'], 'rate'),
    checks_ok: valor(m['checks{fase:carga}'], 'rate'),
    vus_max: m['vus_max'] ? m['vus_max'].values.max : null,
  }
  const texto = [
    'Fase de carga (sin calentamiento):',
    ...filas.map(
      (f) => `  ${f.ruta.padEnd(20)} p50 ${f.p50_ms} ms  p95 ${f.p95_ms} ms  errores ${f.errores}`,
    ),
    `  TOTAL p95 ${total.p95_ms} ms  errores ${total.errores}  checks ${total.checks_ok}`,
    '',
  ].join('\n')
  return {
    stdout: texto,
    [SUMMARY_FILE]: JSON.stringify({ escenario: 'problems_knowledge', total, rutas: filas }, null, 2),
  }
}
