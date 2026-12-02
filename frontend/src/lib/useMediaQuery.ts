import { useEffect, useState } from 'react'

/** Punto de quiebre de escritorio: el `lg` de Tailwind (1024 px). */
export const ESCRITORIO = '(min-width: 1024px)'

/**
 * `true` mientras la ventana cumpla la media query (p. ej. `ESCRITORIO`) y se actualiza al cambiar
 * el tamaño. Sirve cuando no basta con clases de Tailwind: por ejemplo, para mostrar una lista de
 * tarjetas en lugar de una tabla sin dejar las dos en el DOM.
 * Sin `matchMedia` (jsdom en las pruebas) devuelve `valorPorDefecto`, que por omisión es escritorio.
 */
export function useMediaQuery(query: string, valorPorDefecto = true): boolean {
  const [coincide, setCoincide] = useState(() =>
    typeof window.matchMedia === 'function' ? window.matchMedia(query).matches : valorPorDefecto,
  )

  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return
    const consulta = window.matchMedia(query)
    const alCambiar = () => setCoincide(consulta.matches)
    alCambiar()
    consulta.addEventListener('change', alCambiar)
    return () => consulta.removeEventListener('change', alCambiar)
  }, [query])

  return coincide
}
