// API pública de registro de empresas. Contrato: contracts/gateway/openapi.yaml (Plataforma).
// Los nombres de las propiedades son los del contrato tal cual (en inglés).
import { apiGet, apiPost } from './client'

/** Estado del alta (`Status`). */
export type Estado = 'pending_verification' | 'provisioning' | 'active' | 'suspended' | 'error'

/** Sub-paso en curso durante `provisioning` (o el que falló en `error`). */
export type PasoAprovisionamiento = 'databases' | 'services' | 'admin_user'

/** Número de empleados (`company.size`). */
export type Tamano = '1-10' | '11-50' | '51-200' | '201-1000' | '1000+'

/** Cuerpo de `POST /companies` (esquema `HighEndCompany`). */
export interface AltaEmpresa {
  company: {
    name: string
    subdomain: string
    sector?: string
    size?: Tamano
    /** Código ISO 3166-1 alfa-2 (p. ej. MX). */
    country?: string
  }
  admin: { name: string; email: string }
  accepts_terms: true
}

/** Respuesta 202 de `POST /companies` (esquema `RequestCreated`). */
export interface SolicitudCreada {
  id: string
  subdomain: string
  status: Estado
  /** Se envía en `X-Tracking-Token` al consultar el estado. Se entrega una sola vez. */
  tracking_token: string
}

/** Esquema `CompanyStatus`. */
export interface EstadoEmpresa {
  id: string
  subdomain: string
  status: Estado
  /** URL del Service Desk; solo cuando `status` es `active`. */
  url?: string | null
  /** Texto para mostrar al usuario. */
  message?: string | null
  /** Solo con el plan B sin SMTP: enlace de activación que se muestra una sola vez. */
  activation_link?: string | null
  /** Sub-paso reportado por el gateway cuando el aprovisionador notifica etapas (#158). */
  provisioning_step?: PasoAprovisionamiento | null
}

/** Esquema `Availability`. */
export interface Disponibilidad {
  available: boolean
  /** Presente solo si `available` es false. */
  reason?: 'occupied' | 'reserved' | 'invalid'
}

/** Respuesta 200 de `POST /lookup`. */
export interface EmpresaEncontrada {
  subdomain: string
  url: string
}

const BASE = '/api/public/v1'

export const SUBDOMINIO_REGEX = /^[a-z0-9][a-z0-9-]{1,28}[a-z0-9]$/

export function checkSubdomain(subdominio: string, signal?: AbortSignal) {
  return apiGet<Disponibilidad>(
    `${BASE}/subdomains/${encodeURIComponent(subdominio)}/availability`,
    { signal },
  )
}

export function registerCompany(data: AltaEmpresa) {
  return apiPost<SolicitudCreada>(`${BASE}/companies`, data)
}

/** El token del correo es de un solo uso: llama a esta función una sola vez por token. */
export function verifyCompany(token: string) {
  return apiPost<EstadoEmpresa>(`${BASE}/companies/verify`, { token })
}

export function getCompanyStatus(id: string, trackingToken: string) {
  return apiGet<EstadoEmpresa>(`${BASE}/companies/${encodeURIComponent(id)}/status`, {
    headers: { 'X-Tracking-Token': trackingToken },
  })
}

export function lookupCompany(email: string) {
  return apiPost<EmpresaEncontrada>(`${BASE}/lookup`, { email })
}
