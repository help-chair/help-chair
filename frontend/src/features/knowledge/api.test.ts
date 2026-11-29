import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '@/api/client'
import { cargarArticulos } from './api'

function pagina(results: unknown[], next: string | null = null) {
  return new Response(JSON.stringify({ count: results.length, next, previous: null, results }), {
    status: 200,
    headers: { 'Content-Type': 'application/json' },
  })
}

function articuloContrato(cambios: Record<string, unknown> = {}) {
  return {
    id: '5f0c1d9e-0001-4000-8000-000000000001',
    titulo: 'Conectar a la VPN',
    contenido:
      'Resumen rápido\n\n1. Abrir el cliente\n2. Ingresar credenciales\n- Probar la conexión',
    categoria: 'red',
    estado: 'publicado',
    visibilidad: 'empresa',
    autor_id: '0b8f8b1e-6a3c-4c1d-9b2e-3f4a5b6c7d8e',
    creado_en: '2026-11-23T10:00:00Z',
    actualizado_en: '2026-11-23T10:00:00Z',
    publicado_en: '2026-11-23T10:00:00Z',
    archivado_en: null,
    ...cambios,
  }
}

afterEach(() => vi.restoreAllMocks())

describe('cargarArticulos', () => {
  it('pasa los artículos del contrato a la vista: resumen y pasos sin marcas de Markdown', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(pagina([articuloContrato()]))

    const [articulo] = await cargarArticulos()
    expect(articulo).toEqual({
      id: '5f0c1d9e-0001-4000-8000-000000000001',
      titulo: 'Conectar a la VPN',
      resumen: 'Resumen rápido',
      pasos: ['Abrir el cliente', 'Ingresar credenciales', 'Probar la conexión'],
      categoria: 'red',
      estado: 'publicado',
      visibilidad: 'empresa',
      actualizado_en: '2026-11-23T10:00:00Z',
      publicado_en: '2026-11-23T10:00:00Z',
    })
  })

  it('conserva borradores sin título ni categoría', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      pagina([
        articuloContrato({ titulo: '', contenido: '', categoria: null, estado: 'borrador' }),
      ]),
    )

    const [articulo] = await cargarArticulos()
    expect(articulo).toMatchObject({
      titulo: 'Artículo sin título',
      resumen: '',
      pasos: [],
      categoria: null,
      estado: 'borrador',
    })
  })

  it('lee todas las páginas con page y page_size', async () => {
    const spy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        pagina([articuloContrato()], 'http://127.0.0.1:8006/api/knowledge/v1/articulos/?page=2'),
      )
      .mockResolvedValueOnce(
        pagina([articuloContrato({ id: '5f0c1d9e-0002-4000-8000-000000000002' })]),
      )

    expect(await cargarArticulos()).toHaveLength(2)
    expect(spy.mock.calls.map(([url]) => String(url))).toEqual([
      '/api/knowledge/v1/articulos/?page=1&page_size=100',
      '/api/knowledge/v1/articulos/?page=2&page_size=100',
    ])
  })

  it('si el servicio no responde, propaga el error (sin datos de ejemplo)', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('Failed to fetch'))
    const error = await cargarArticulos().catch((e: unknown) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).status).toBe(0)
  })
})
