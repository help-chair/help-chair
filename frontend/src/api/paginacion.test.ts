import { describe, expect, it, vi } from 'vitest'
import { leerTodasLasPaginas } from './paginacion'

describe('leerTodasLasPaginas', () => {
  it('pide páginas de 100 hasta que ya no hay `next`', async () => {
    const leer = vi
      .fn()
      .mockResolvedValueOnce({
        count: 3,
        next: 'http://backend/?page=2',
        previous: null,
        results: [1, 2],
      })
      .mockResolvedValueOnce({
        count: 3,
        next: null,
        previous: 'http://backend/?page=1',
        results: [3],
      })

    expect(await leerTodasLasPaginas(leer)).toEqual([1, 2, 3])
    expect(leer.mock.calls).toEqual([
      [1, 100],
      [2, 100],
    ])
  })

  it('con una lista vacía hace una sola petición', async () => {
    const leer = vi.fn().mockResolvedValue({ count: 0, next: null, previous: null, results: [] })
    expect(await leerTodasLasPaginas(leer)).toEqual([])
    expect(leer).toHaveBeenCalledTimes(1)
  })
})
