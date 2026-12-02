// Tests del cliente HTTP de Peticiones (src/api/requests.ts).
// Verifica las rutas, el método HTTP y la serialización según contracts/requests/openapi.yaml.

import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  actualizarPeticion,
  cambiarEstadoPeticion,
  crearPeticion,
  enviarEncuestaPeticion,
  listarPeticiones,
  listarServicios,
  obtenerPeticion,
} from './requests'

function json(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

const peticionBase = {
  id: 'uuid-1',
  tipo: 'servicio' as const,
  servicio: 3,
  titulo: 'Acceso a servidor',
  descripcion: 'Necesito acceso SSH',
  estado: 'nuevo',
  estado_aprobacion: 'pendiente',
  aprobador_id: undefined,
  aprobada_en: null,
  motivo_rechazo: null,
  solicitante_id: 'usr-1',
  asignado_a_id: null,
  evento_id: '',
  motivo_cancelacion: null,
  creada: '2026-11-28T10:00:00Z',
  actualizada: '2026-11-28T10:00:00Z',
  cerrada_en: null,
  encuesta: null,
}

afterEach(() => vi.restoreAllMocks())

describe('listarPeticiones', () => {
  it('llama a GET /api/requests/v1/peticiones/ sin filtros', async () => {
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockImplementation(() => Promise.resolve(json([peticionBase])))

    const resultado = await listarPeticiones()

    expect(spy).toHaveBeenCalledOnce()
    const url = String((spy.mock.calls[0] as [RequestInfo])[0])
    expect(url).toContain('/api/requests/v1/peticiones/')
    expect(resultado).toHaveLength(1)
    expect(resultado[0].id).toBe('uuid-1')
  })

  it('agrega query params cuando se pasan filtros', async () => {
    const spy = vi.spyOn(globalThis, 'fetch').mockImplementation(() => Promise.resolve(json([])))

    await listarPeticiones({ solicitante_id: 'usr-5', estado: 'nuevo' })

    const url = String((spy.mock.calls[0] as [RequestInfo])[0])
    expect(url).toContain('solicitante_id=usr-5')
    expect(url).toContain('estado=nuevo')
  })
})

describe('crearPeticion', () => {
  it('llama a POST /api/requests/v1/peticiones/ con el body correcto', async () => {
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockImplementation(() => Promise.resolve(json(peticionBase, 201)))

    const creada = await crearPeticion({
      tipo: 'servicio',
      servicio: 3,
      titulo: 'Acceso a servidor',
      descripcion: 'Necesito acceso SSH',
      solicitante_id: 'usr-1',
    })

    expect(spy).toHaveBeenCalledOnce()
    const [url, init] = spy.mock.calls[0] as [string, RequestInit]
    expect(url).toContain('/api/requests/v1/peticiones/')
    expect(init.method).toBe('POST')
    const body = JSON.parse(init.body as string) as Record<string, unknown>
    expect(body.servicio).toBe(3)
    expect(creada.id).toBe('uuid-1')
  })
})

describe('obtenerPeticion', () => {
  it('llama a GET /api/requests/v1/peticiones/{id}/', async () => {
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockImplementation(() => Promise.resolve(json(peticionBase)))

    const resultado = await obtenerPeticion('uuid-1')

    const url = String((spy.mock.calls[0] as [RequestInfo])[0])
    expect(url).toContain('/api/requests/v1/peticiones/uuid-1/')
    expect(resultado.titulo).toBe('Acceso a servidor')
  })
})

describe('actualizarPeticion', () => {
  it('llama a PATCH /api/requests/v1/peticiones/{id}/ con los cambios', async () => {
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockImplementation(() => Promise.resolve(json({ ...peticionBase, titulo: 'Actualizado' })))

    const actualizada = await actualizarPeticion('uuid-1', { titulo: 'Actualizado' })

    const [url, init] = spy.mock.calls[0] as [string, RequestInit]
    expect(url).toContain('/api/requests/v1/peticiones/uuid-1/')
    expect(init.method).toBe('PATCH')
    expect(actualizada.titulo).toBe('Actualizado')
  })
})

describe('cambiarEstadoPeticion', () => {
  it('llama a POST /api/requests/v1/peticiones/{id}/cambiar-estado/', async () => {
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockImplementation(() =>
        Promise.resolve(
          json({ ...peticionBase, estado: 'cancelado', motivo_cancelacion: 'Ya no aplica' }),
        ),
      )

    const res = await cambiarEstadoPeticion('uuid-1', {
      estado: 'cancelado',
      motivo_cancelacion: 'Ya no aplica',
    })

    const [url, init] = spy.mock.calls[0] as [string, RequestInit]
    expect(url).toContain('/api/requests/v1/peticiones/uuid-1/cambiar-estado/')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body as string)).toEqual({
      estado: 'cancelado',
      motivo_cancelacion: 'Ya no aplica',
    })
    expect(res.estado).toBe('cancelado')
  })
})

describe('enviarEncuestaPeticion', () => {
  it('llama a POST /api/requests/v1/peticiones/{id}/encuesta/', async () => {
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockImplementation(() =>
        Promise.resolve(
          json(
            { calificacion: 5, comentario: 'Excelente', respondida_en: '2026-11-28T12:00:00Z' },
            201,
          ),
        ),
      )

    const encuesta = await enviarEncuestaPeticion('uuid-1', 5, 'Excelente')

    const [url, init] = spy.mock.calls[0] as [string, RequestInit]
    expect(url).toContain('/api/requests/v1/peticiones/uuid-1/encuesta/')
    expect(init.method).toBe('POST')
    expect(encuesta.calificacion).toBe(5)
  })
})

describe('listarServicios', () => {
  it('llama a GET /api/requests/v1/servicios/', async () => {
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockImplementation(() =>
        Promise.resolve(
          json([{ id: 1, nombre: 'Acceso VPN', descripcion: '', activo: true, creado_en: '' }]),
        ),
      )

    const servicios = await listarServicios()

    const url = String((spy.mock.calls[0] as [RequestInfo])[0])
    expect(url).toContain('/api/requests/v1/servicios/')
    expect(servicios).toHaveLength(1)
  })
})
