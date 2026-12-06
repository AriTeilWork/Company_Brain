/**
 * Where the web client finds the Company Brain API.
 *
 * The default `/api/v1/` is a same-origin path: in production Nginx serves the
 * web build and forwards `/api/` to FastAPI on the same host, and in
 * development the Vite dev server proxies `/api/` to the local backend
 * (see vite.config.ts). Set VITE_API_BASE_URL only to point the client at an
 * API on another origin; that API must then allow CORS.
 */
export const DEFAULT_API_BASE_URL = '/api/v1/'

/** Ensures the base URL ends with exactly one slash, so relative paths resolve under it. */
export function normalizeBaseUrl(value: string | undefined): string {
  const trimmed = value?.trim()
  if (!trimmed) return DEFAULT_API_BASE_URL
  return trimmed.replace(/\/+$/, '') + '/'
}

export const apiBaseUrl = normalizeBaseUrl(import.meta.env.VITE_API_BASE_URL)
