import { useEffect, useState } from 'react'

const CONSULTA_ESCRITORIO = '(min-width: 1024px)'

/**
 * Devuelve `true` en escritorio (≥ 1024 px) y `false` en móvil/tablet.
 * Si el entorno (p. ej. jsdom en pruebas) no implementa `matchMedia`, asume escritorio.
 */
export function useEsEscritorio(): boolean {
  const [esEscritorio, setEsEscritorio] = useState(() =>
    typeof window !== 'undefined' && typeof window.matchMedia === 'function'
      ? window.matchMedia(CONSULTA_ESCRITORIO).matches
      : true,
  )

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return
    const media = window.matchMedia(CONSULTA_ESCRITORIO)
    setEsEscritorio(media.matches)
    const alCambiar = (evento: MediaQueryListEvent) => setEsEscritorio(evento.matches)
    media.addEventListener('change', alCambiar)
    return () => media.removeEventListener('change', alCambiar)
  }, [])

  return esEscritorio
}
