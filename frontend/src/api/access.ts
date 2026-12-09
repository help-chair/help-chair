// Endpoints de Accesos usados por el sitio. Contrato: contracts/access/openapi.yaml.
import { apiDelete, apiGet, apiPatch, apiPost } from './client'
import type {
  ActualizacionUsuario,
  Credenciales,
  Departamento,
  InvitacionUsuario,
  Rol,
  Sesion,
  Usuario,
  UsuarioActual,
} from '@/features/access/types'

const BASE = '/api/access/v1'

/**
 * Token de acceso de la sesión. Vive SOLO en memoria: `AGENTS.md` prohíbe guardar credenciales en
 * localStorage/sessionStorage, así que al recargar la página hay que volver a iniciar sesión.
 * Cuando Accesos entregue el token de refresco en una cookie httpOnly, la sesión sobrevivirá
 * a la recarga sin exponer nada al JavaScript de la página.
 */
let accessToken: string | null = null
let refreshToken: string | null = null
let sessionVersion = 0

/** Cambia al entrar/salir; una renovación conserva la identidad de la sesión. */
export function getSessionVersion(): number {
  return sessionVersion
}
const sessionListeners = new Set<(sesion: Sesion | null) => void>()

/** La sesión renovada se propaga a React sin persistir credenciales. */
export function subscribeSession(listener: (sesion: Sesion | null) => void): () => void {
  sessionListeners.add(listener)
  return () => {
    sessionListeners.delete(listener)
  }
}

export function applyRefreshedSession(sesion: Sesion | null): void {
  accessToken = sesion?.acceso ?? null
  refreshToken = sesion?.refresco ?? null
  if (!sesion) sessionVersion++
  sessionListeners.forEach((listener) => listener(sesion))
}

export function setAccessToken(token: string | null): void {
  accessToken = token
}

export function setRefreshToken(token: string | null): void {
  sessionVersion++
  refreshToken = token
}

export function getRefreshToken(): string | null {
  return refreshToken
}

/** Token de acceso vigente; `src/api/client.ts` lo agrega como `Authorization: Bearer`. */
export function getAccessToken(): string | null {
  return accessToken
}

// --- Autenticación ---

export function login(credenciales: Credenciales) {
  return apiPost<Sesion>(`${BASE}/login`, credenciales)
}

export function refreshSession(refresco: string) {
  return apiPost<Sesion>(`${BASE}/refresh`, { refresco })
}

export function logout(refresco: string) {
  return apiPost<void>(`${BASE}/logout`, { refresco })
}

// --- Cuenta ---

/** Activa la cuenta del administrador inicial con el token del correo (un solo uso). */
export function activateAccount(token: string, password: string) {
  return apiPost<void>(`${BASE}/activate`, { token, password })
}

export function getCurrentUser() {
  return apiGet<UsuarioActual>(`${BASE}/me`)
}

/** Marca el onboarding como terminado al guardar el último paso del asistente. */
export function completeOnboarding() {
  return apiPatch<UsuarioActual>(`${BASE}/me/onboarding`, { completed: true })
}

// --- Usuarios, roles y departamentos ---

export function listUsers(filtros: { rol?: string; estado?: string; buscar?: string } = {}) {
  const query = new URLSearchParams()
  if (filtros.rol) query.set('rol', filtros.rol)
  if (filtros.estado) query.set('estado', filtros.estado)
  if (filtros.buscar) query.set('buscar', filtros.buscar)
  const sufijo = query.toString()
  return apiGet<{ resultados: Usuario[] }>(`${BASE}/usuarios${sufijo ? `?${sufijo}` : ''}`)
}

export function inviteUser(invitacion: InvitacionUsuario) {
  return apiPost<Usuario>(`${BASE}/usuarios`, invitacion)
}

export function updateUser(id: string, cambios: ActualizacionUsuario) {
  return apiPatch<Usuario>(`${BASE}/usuarios/${encodeURIComponent(id)}`, cambios)
}

/** Levanta el bloqueo por intentos fallidos y reinicia el contador. */
export function unlockUser(id: string) {
  return apiPost<Usuario>(`${BASE}/usuarios/${encodeURIComponent(id)}/desbloquear`, {})
}

/** Emite un enlace nuevo para una cuenta con invitación pendiente y lo envía por correo. */
export function resendInvitation(id: string) {
  return apiPost<Usuario>(`${BASE}/usuarios/${encodeURIComponent(id)}/reenviar-invitacion`, {})
}

/** Elimina una cuenta con invitación pendiente o suspendida (409 si está activa). */
export function deleteUser(id: string) {
  return apiDelete<void>(`${BASE}/usuarios/${encodeURIComponent(id)}`)
}

export function listRoles() {
  return apiGet<{ resultados: Rol[] }>(`${BASE}/roles`)
}

/** Crea un departamento. Lo usa el asistente de onboarding; requiere `empresa:configurar`. */
export function createDepartment(nombre: string) {
  return apiPost<Departamento>(`${BASE}/departamentos`, { nombre })
}

export function listDepartments() {
  return apiGet<{ resultados: Departamento[] }>(`${BASE}/departamentos`)
}
