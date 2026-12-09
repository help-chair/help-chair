// Enrutador mínimo basado en la History API (sin dependencias adicionales).
import { useEffect, useState } from 'react'

/** Cambia de ruta. Con `replace`, sustituye la entrada actual del historial (no deja volver atrás). */
export function navigate(to: string, { replace = false }: { replace?: boolean } = {}): void {
  if (replace) window.history.replaceState({}, '', to)
  else window.history.pushState({}, '', to)
  window.dispatchEvent(new PopStateEvent('popstate'))
}

/**
 * Quita la query de la URL sin recargar (p. ej. `?token=…` de un enlace de un solo uso), para que
 * no quede en el historial ni se reenvíe al recargar.
 */
export function clearQuery(): void {
  window.history.replaceState(window.history.state, '', window.location.pathname)
}

export function usePath(): string {
  const [path, setPath] = useState(window.location.pathname)
  useEffect(() => {
    const onChange = () => setPath(window.location.pathname)
    window.addEventListener('popstate', onChange)
    return () => window.removeEventListener('popstate', onChange)
  }, [])
  return path
}

/** Compara "/estado/:id" con "/estado/abc" → { id: "abc" }; null si no coincide. */
export function matchPath(pattern: string, path: string): Record<string, string> | null {
  const a = pattern.split('/').filter(Boolean)
  const b = path.split('/').filter(Boolean)
  if (a.length !== b.length) return null
  const params: Record<string, string> = {}
  for (let i = 0; i < a.length; i++) {
    if (a[i].startsWith(':')) params[a[i].slice(1)] = decodeURIComponent(b[i])
    else if (a[i] !== b[i]) return null
  }
  return params
}

export function queryParam(name: string): string | null {
  return new URLSearchParams(window.location.search).get(name)
}

/**
 * Navegación fuera del SPA (p. ej. al subdominio de una empresa). Es un objeto para que las
 * pruebas puedan espiar `abrir` sin recargar la página.
 */
export const navegador = {
  abrir(url: string): void {
    window.location.assign(url)
  },
}
