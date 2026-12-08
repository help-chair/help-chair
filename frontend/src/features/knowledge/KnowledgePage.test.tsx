import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { KnowledgePage } from './KnowledgePage'
import type { Articulo } from './types'

// Fixture con la forma que entrega api.ts a partir del contrato. La lectura desde la API se
// prueba en api.test.ts.

function articulo(cambios: Partial<Articulo> & Pick<Articulo, 'id' | 'titulo'>): Articulo {
  return {
    resumen: '',
    pasos: [],
    categoria: 'red',
    estado: 'publicado',
    visibilidad: 'empresa',
    actualizado_en: '2026-11-20T10:00:00Z',
    publicado_en: '2026-11-18T10:00:00Z',
    ...cambios,
  }
}

function crearArticulos(): Articulo[] {
  return [
    articulo({
      id: '5f0c1d9e-0001-4000-8000-000000000001',
      titulo: 'Cómo reconectarte al Wi-Fi del edificio B',
      resumen: 'Si la red HC-Corporativa se desconecta en los pisos 2 y 3, sigue estos pasos.',
      pasos: [
        'Olvida la red HC-Corporativa en tu equipo.',
        'Conéctate de nuevo con tu usuario de la empresa.',
      ],
      actualizado_en: '2026-11-26T10:00:00Z',
    }),
    articulo({
      id: '5f0c1d9e-0002-4000-8000-000000000002',
      titulo: 'Desbloquear tu cuenta después de cambiar la contraseña',
      resumen: 'Tu cuenta se bloquea si un dispositivo sigue usando la contraseña anterior.',
      categoria: 'accesos',
    }),
    articulo({
      id: '5f0c1d9e-0003-4000-8000-000000000003',
      titulo: 'La VPN se desconecta sola: solución temporal',
      resumen: 'La sesión dura 30 minutos mientras se ajusta el concentrador.',
      visibilidad: 'soporte',
    }),
    articulo({
      id: '5f0c1d9e-0004-4000-8000-000000000004',
      titulo: 'Acelerar las consultas del ERP en el cierre de mes',
      resumen: 'Borrador en revisión.',
      categoria: 'erp_finanzas',
      estado: 'borrador',
      visibilidad: 'soporte',
      publicado_en: null,
    }),
    articulo({
      id: '5f0c1d9e-0005-4000-8000-000000000005',
      titulo: 'Correos que no salen por el certificado del servidor',
      categoria: 'correo',
      estado: 'archivado',
      visibilidad: 'soporte',
    }),
  ]
}

function renderPagina(cargar: () => Promise<Articulo[]> = () => Promise.resolve(crearArticulos())) {
  const user = userEvent.setup()
  render(<KnowledgePage cargarArticulos={cargar} />)
  return { user }
}

describe('KnowledgePage', () => {
  it('lista los artículos del servicio con su categoría, audiencia y estado', async () => {
    renderPagina()

    const lista = await screen.findByRole('heading', { name: 'Todos los artículos' })
    const resultados = within(lista.closest('section')!)
    expect(resultados.getAllByRole('listitem')).toHaveLength(5)
    expect(resultados.getByText('Borrador')).toBeInTheDocument()
    expect(resultados.getByText('Archivado')).toBeInTheDocument()
    expect(resultados.getAllByText('Solo soporte')).toHaveLength(3)
    // Una categoría nueva del servicio se muestra con su código, sin inventar otra.
    expect(resultados.getByText('Erp finanzas')).toBeInTheDocument()
    // Sin votos ni consultas inventados: el contrato no los tiene.
    expect(screen.queryByText(/% útil/)).not.toBeInTheDocument()
    expect(screen.queryByText(/\d+ consultas/)).not.toBeInTheDocument()
  })

  it('cuenta los artículos por estado y filtra con esos botones', async () => {
    const { user } = renderPagina()
    const estados = within(await screen.findByRole('group', { name: 'Filtrar por estado' }))

    expect(estados.getByRole('button', { name: /Publicados\s*3/ })).toBeInTheDocument()
    expect(estados.getByRole('button', { name: /Borradores\s*1/ })).toBeInTheDocument()
    expect(estados.getByRole('button', { name: /Archivados\s*1/ })).toBeInTheDocument()

    await user.click(estados.getByRole('button', { name: /Archivados/ }))
    expect(estados.getByRole('button', { name: /Archivados/ })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    const lista = within(screen.getByRole('heading', { name: 'Archivados' }).closest('section')!)
    expect(lista.getAllByRole('listitem')).toHaveLength(1)
    expect(lista.getByText(/Correos que no salen/)).toBeInTheDocument()
  })

  it('muestra los borradores por revisar y abre uno', async () => {
    const { user } = renderPagina()
    const tarjeta = (await screen.findByText('Borradores por revisar')).closest('div.rounded-xl')!

    await user.click(within(tarjeta as HTMLElement).getByRole('button', { name: /ERP/ }))
    expect(
      await screen.findByRole('heading', {
        level: 3,
        name: 'Acelerar las consultas del ERP en el cierre de mes',
      }),
    ).toBeInTheDocument()
  })

  it('encuentra artículos aunque se escriba sin acentos ni guiones', async () => {
    const { user } = renderPagina()
    await screen.findByRole('heading', { name: 'Todos los artículos' })

    await user.type(screen.getByLabelText('Buscar en la Base de Conocimiento'), 'wifi edificio')
    await user.click(screen.getByRole('button', { name: 'Buscar solución' }))

    // «wifi» también aparece en la categoría «Red y Wi-Fi» de la VPN, pero el título pesa más.
    const lista = within(
      screen
        .getByRole('heading', { name: /2 resultados para «wifi edificio»/ })
        .closest('section')!,
    )
    const tarjetas = lista.getAllByRole('listitem')
    expect(tarjetas).toHaveLength(2)
    expect(tarjetas[0]).toHaveTextContent('Cómo reconectarte al Wi-Fi del edificio B')
    expect(tarjetas[1]).toHaveTextContent('La VPN se desconecta sola')
  })

  it('filtra por las categorías presentes y ofrece limpiar cuando no hay resultados', async () => {
    const { user } = renderPagina()
    const categorias = within(await screen.findByRole('group', { name: 'Filtrar por categoría' }))
    expect(categorias.getByRole('button', { name: 'Red y Wi-Fi · 2' })).toBeInTheDocument()
    expect(categorias.queryByRole('button', { name: /Base de datos/ })).not.toBeInTheDocument()

    await user.click(categorias.getByRole('button', { name: 'Correo · 1' }))
    await user.type(screen.getByLabelText('Buscar en la Base de Conocimiento'), 'impresora')
    await user.click(screen.getByRole('button', { name: 'Buscar solución' }))
    expect(screen.getByText('No encontramos artículos para «impresora»')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Limpiar búsqueda' }))
    expect(screen.getByRole('heading', { name: 'Todos los artículos' })).toBeInTheDocument()
    expect(categorias.getByRole('button', { name: /Todas/ })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
  })

  it('abre un artículo con su resumen, pasos y relacionados publicados', async () => {
    const { user } = renderPagina()
    await user.click(
      await screen.findByRole('button', { name: 'Cómo reconectarte al Wi-Fi del edificio B' }),
    )

    expect(
      screen.getByRole('heading', { level: 3, name: 'Cómo reconectarte al Wi-Fi del edificio B' }),
    ).toBeInTheDocument()
    expect(screen.getByText(/se desconecta en los pisos 2 y 3/)).toBeInTheDocument()
    const pasos = within(screen.getByRole('heading', { name: 'Pasos' }).closest('section')!)
    expect(pasos.getAllByRole('listitem')).toHaveLength(2)
    expect(screen.getByRole('button', { name: /La VPN se desconecta sola/ })).toBeInTheDocument()
    expect(screen.queryByText(/¿Te resultó útil/)).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Volver a la Base de Conocimiento' }))
    expect(screen.getByRole('heading', { name: 'Todos los artículos' })).toBeInTheDocument()
  })

  it('avisa cuando el servicio todavía no tiene artículos', async () => {
    renderPagina(() => Promise.resolve([]))
    expect(
      await screen.findByText('Aún no hay artículos en la Base de Conocimiento'),
    ).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Limpiar búsqueda' })).not.toBeInTheDocument()
  })

  it('muestra un error con reintento si el servicio no responde', async () => {
    const cargar = vi
      .fn<() => Promise<Articulo[]>>()
      .mockRejectedValueOnce(new Error('sin conexión'))
      .mockResolvedValueOnce(crearArticulos())
    const { user } = renderPagina(cargar)

    const alerta = await screen.findByRole('alert')
    expect(alerta).toHaveTextContent('No se pudieron cargar los artículos.')

    await user.click(within(alerta).getByRole('button', { name: 'Reintentar' }))
    expect(await screen.findByRole('heading', { name: 'Todos los artículos' })).toBeInTheDocument()
    expect(cargar).toHaveBeenCalledTimes(2)
  })

  it('oculta el panel editorial de borradores y estados cuando esSoporte es false', async () => {
    render(
      <KnowledgePage cargarArticulos={() => Promise.resolve(crearArticulos())} esSoporte={false} />,
    )
    expect(await screen.findByRole('heading', { name: 'Todos los artículos' })).toBeInTheDocument()
    expect(screen.queryByText('Estado de los artículos')).not.toBeInTheDocument()
    expect(screen.queryByText('Borradores por revisar')).not.toBeInTheDocument()
  })

  it('registra uso y valoración de utilidad al votar un artículo publicado', async () => {
    const llamadas: { url: string; method: string; body?: unknown }[] = []
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      const body = init?.body ? JSON.parse(String(init.body)) : undefined
      llamadas.push({ url, method, body })
      if (url.endsWith('/usos/')) {
        return new Response(
          JSON.stringify({
            id: 1,
            interaccion_id: '00000000-0000-4000-8000-000000000099',
            articulo_id: '5f0c1d9e-0001-4000-8000-000000000001',
            registrado_en: '2026-11-26T10:00:00Z',
          }),
          { status: 201, headers: { 'Content-Type': 'application/json' } },
        )
      }
      return new Response(
        JSON.stringify({
          articulo_id: '5f0c1d9e-0001-4000-8000-000000000001',
          interaccion_id: '00000000-0000-4000-8000-000000000099',
          util: true,
          creado_en: '2026-11-26T10:00:00Z',
          actualizado_en: '2026-11-26T10:00:00Z',
        }),
        { status: 201, headers: { 'Content-Type': 'application/json' } },
      )
    })

    const { user } = renderPagina()
    await user.click(
      await screen.findByRole('button', { name: 'Cómo reconectarte al Wi-Fi del edificio B' }),
    )
    await user.click(screen.getByRole('button', { name: /sí, me sirvió/i }))

    expect(await screen.findByText('¡Gracias por tu valoración!')).toBeInTheDocument()
    expect(llamadas.some((l) => l.url.endsWith('/usos/') && l.method === 'POST')).toBe(true)
    expect(llamadas.some((l) => l.url.endsWith('/valoracion/') && l.method === 'PUT')).toBe(true)
    vi.restoreAllMocks()
  })
})
