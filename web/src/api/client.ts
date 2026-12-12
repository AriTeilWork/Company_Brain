import { apiBaseUrl, normalizeBaseUrl } from './config.ts'
import { ApiError, errorKindForStatus } from './errors.ts'

export type QueryValue = string | number | boolean | null | undefined

export interface RequestOptions {
  /** Aborts the request, e.g. when the user navigates away or starts a newer request. */
  signal?: AbortSignal
  /** Query parameters; null, undefined and empty strings are left out. */
  query?: Record<string, QueryValue>
  /** Job-specific bearer token for an Ask poll. */
  bearerToken?: string
}

export interface ApiClientOptions {
  baseUrl?: string
  /** Requests slower than this fail with kind 'timeout'. */
  timeoutMs?: number
  fetch?: typeof fetch
}

export const DEFAULT_TIMEOUT_MS = 30_000

export interface ApiClient {
  readonly baseUrl: string
  /** GET a JSON response. Use paths relative to the base URL, e.g. `customers/CUST-002`. */
  getJson<T>(path: string, options?: RequestOptions): Promise<T>
  /** POST a JSON body and read the JSON response. */
  postJson<T>(path: string, body: unknown, options?: RequestOptions): Promise<T>
  /** GET a binary response, e.g. an agreement PDF. */
  getBlob(path: string, accept: string, options?: RequestOptions): Promise<Blob>
}

/** Encodes one path segment, such as a record ID, so it cannot change the path. */
export function pathSegment(value: string): string {
  return encodeURIComponent(value)
}

export function createApiClient(options: ApiClientOptions = {}): ApiClient {
  // A configured base URL without a trailing slash (e.g. '/api/v1') still resolves paths under it.
  const baseUrl = options.baseUrl === undefined ? apiBaseUrl : normalizeBaseUrl(options.baseUrl)
  const timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS
  const fetchImpl = options.fetch ?? ((input, init) => globalThis.fetch(input, init))

  function buildUrl(path: string, query: RequestOptions['query']): URL {
    if (path.startsWith('/') || path.includes('\\') || /^[a-z][a-z0-9+.-]*:/i.test(path)) {
      throw new TypeError("Use a path relative to the API base URL, without a leading '/'.")
    }
    const base = new URL(baseUrl, globalThis.location?.origin ?? 'http://localhost')
    const url = new URL(path, base)
    // A path such as '../x' must not escape the API base path.
    if (url.origin !== base.origin || !url.pathname.startsWith(base.pathname)) {
      throw new TypeError('The path must stay under the API base URL.')
    }
    for (const [name, value] of Object.entries(query ?? {})) {
      if (value === null || value === undefined || value === '') continue
      url.searchParams.set(name, String(value))
    }
    return url
  }

  async function send(path: string, accept: string, options: RequestOptions, body?: string): Promise<Sent> {
    const url = buildUrl(path, options.query)
    const timeout = AbortSignal.timeout(timeoutMs)
    const signal = options.signal ? AbortSignal.any([options.signal, timeout]) : timeout

    const headers: Record<string, string> = { Accept: accept }
    if (body !== undefined) headers['Content-Type'] = 'application/json'
    if (options.bearerToken) headers.Authorization = `Bearer ${options.bearerToken}`
    let response: Response
    try {
      response = await fetchImpl(url, {
        method: body === undefined ? 'GET' : 'POST',
        headers,
        signal,
        ...(body !== undefined ? { body } : {}),
        ...(options.bearerToken ? { redirect: 'error' as const } : {}),
      })
    } catch (error) {
      throw toRequestError(error, options.signal, timeout)
    }

    if (!response.ok) {
      const detail = await readErrorDetail(response, options.signal, timeout)
      throw new ApiError(
        errorKindForStatus(response.status),
        `The API returned HTTP ${response.status}.`,
        { status: response.status, detail },
      )
    }
    return { response, timeout }
  }

  // Reads the body; a body cut off by cancellation or timeout is reported as such, not as invalid.
  async function read<T>(sent: Sent, reader: () => Promise<T>, callerSignal: AbortSignal | undefined): Promise<T> {
    try {
      return await reader()
    } catch (error) {
      if (callerSignal?.aborted || sent.timeout.aborted) throw toRequestError(error, callerSignal, sent.timeout)
      throw new ApiError('invalid-response', 'The API returned an invalid response.', {
        status: sent.response.status,
        cause: error,
      })
    }
  }

  async function json<T>(path: string, options: RequestOptions, requestBody?: string): Promise<T> {
    const sent = await send(path, 'application/json', options, requestBody)
    const body = await read(sent, () => sent.response.json() as Promise<unknown>, options.signal)
    if (body === null || body === undefined) {
      throw new ApiError('invalid-response', 'The API returned an empty response.', { status: sent.response.status })
    }
    return body as T
  }

  return {
    baseUrl,
    getJson: (path, options = {}) => json(path, options),
    postJson: (path, body, options = {}) => json(path, options, JSON.stringify(body) ?? 'null'),
    async getBlob(path: string, accept: string, options: RequestOptions = {}): Promise<Blob> {
      const sent = await send(path, accept, options)
      return read(sent, () => sent.response.blob(), options.signal)
    },
  }
}

interface Sent {
  response: Response
  timeout: AbortSignal
}

function toRequestError(error: unknown, callerSignal: AbortSignal | undefined, timeout: AbortSignal): unknown {
  // The caller cancelled: pass the AbortError on so callers can ignore it.
  if (callerSignal?.aborted) return callerSignal.reason
  if (timeout.aborted) return new ApiError('timeout', 'The API request timed out.', { cause: error })
  return new ApiError('network', 'The API could not be reached.', { cause: error })
}

async function readErrorDetail(
  response: Response,
  callerSignal: AbortSignal | undefined,
  timeout: AbortSignal,
): Promise<unknown> {
  try {
    const body: unknown = await response.json()
    if (body !== null && typeof body === 'object' && 'detail' in body) return body.detail
  } catch (error) {
    // Cancelled or timed out while reading the error body: report that, not the HTTP status.
    if (callerSignal?.aborted || timeout.aborted) throw toRequestError(error, callerSignal, timeout)
    // Otherwise the body is not JSON; the status code is enough.
  }
  return undefined
}

/** The API client the app uses, configured from VITE_API_BASE_URL. */
export const api = createApiClient()
