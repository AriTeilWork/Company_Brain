/**
 * Why an API call failed. Screens use this to show the right message:
 * - not-found: the record does not exist (HTTP 404)
 * - validation: the request was rejected (HTTP 400/422)
 * - server: the API failed (HTTP 5xx)
 * - unexpected-status: any other non-success status
 * - network: the API could not be reached
 * - timeout: the API did not answer in time
 * - invalid-response: the API answered with something that is not the expected JSON
 */
export type ApiErrorKind =
  | 'not-found'
  | 'validation'
  | 'server'
  | 'unexpected-status'
  | 'network'
  | 'timeout'
  | 'invalid-response'

export class ApiError extends Error {
  readonly kind: ApiErrorKind
  readonly status: number | undefined
  /** The FastAPI `detail` value, when the error response had one. */
  readonly detail: unknown

  constructor(kind: ApiErrorKind, message: string, options: { status?: number; detail?: unknown; cause?: unknown } = {}) {
    super(message, { cause: options.cause })
    this.name = 'ApiError'
    this.kind = kind
    this.status = options.status
    this.detail = options.detail
  }
}

export function isApiError(error: unknown, kind?: ApiErrorKind): error is ApiError {
  return error instanceof ApiError && (kind === undefined || error.kind === kind)
}

/**
 * True when the caller cancelled the request (navigation or a newer request).
 * Such errors are expected and should not be shown to the user.
 */
export function isAbortError(error: unknown): boolean {
  // Checked by name: browsers, Node and test environments use different DOMException classes.
  return typeof error === 'object' && error !== null && 'name' in error && error.name === 'AbortError'
}

export function errorKindForStatus(status: number): ApiErrorKind {
  if (status === 404) return 'not-found'
  if (status === 400 || status === 422) return 'validation'
  if (status >= 500) return 'server'
  return 'unexpected-status'
}
