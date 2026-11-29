import { clearQuery, matchPath, navigate } from './routing'

describe('matchPath', () => {
  it('extrae parámetros', () => {
    expect(matchPath('/estado/:id', '/estado/abc-123')).toEqual({ id: 'abc-123' })
  })
  it('devuelve null si no coincide', () => {
    expect(matchPath('/estado/:id', '/registro')).toBeNull()
    expect(matchPath('/estado/:id', '/estado')).toBeNull()
  })
  it('ignora la barra final', () => {
    expect(matchPath('/registro', '/registro/')).toEqual({})
  })
})

describe('navigate y clearQuery', () => {
  afterEach(() => window.history.pushState({}, '', '/'))

  it('con replace no agrega una entrada al historial', () => {
    window.history.pushState({}, '', '/verificar')
    const antes = window.history.length
    navigate('/estado/abc', { replace: true })
    expect(window.location.pathname).toBe('/estado/abc')
    expect(window.history.length).toBe(antes)
  })

  it('clearQuery quita el token de la URL sin cambiar la ruta', () => {
    window.history.pushState({}, '', '/activar?token=secreto')
    clearQuery()
    expect(window.location.pathname).toBe('/activar')
    expect(window.location.search).toBe('')
  })
})
