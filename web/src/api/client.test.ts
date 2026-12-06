import { describe, expect, test, vi } from 'vitest'
import { createApiClient, pathSegment } from './client.ts'
import { normalizeBaseUrl } from './config.ts'
import { ApiError, isAbortError, isApiError } from './errors.ts'
import type { ListResponse } from './types.ts'

type FetchMock = ReturnType<typeof vi.fn<typeof fetch>>

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function clientWith(fetchMock: FetchMock, baseUrl = '/api/v1/', timeoutMs = 30_000) {
  return createApiClient({ baseUrl, fetch: fetchMock, timeoutMs })
}

function requestedUrl(fetchMock: FetchMock): URL {
  return new URL(String(fetchMock.mock.calls[0][0]))
}

async function failure(promise: Promise<unknown>): Promise<unknown> {
  try {
    await promise
  } catch (error) {
    return error
  }
  throw new Error('Expected the request to fail.')
}

describe('base URL', () => {
  test.each([
    [undefined, '/api/v1/'],
    ['', '/api/v1/'],
    ['  ', '/api/v1/'],
    ['/api/v1', '/api/v1/'],
    ['http://127.0.0.1:8000/api/v1//', 'http://127.0.0.1:8000/api/v1/'],
  ])('normalizes %s to %s', (value, expected) => {
    expect(normalizeBaseUrl(value)).toBe(expected)
  })

  test('same-origin default sends requests to /api/v1/ on the page origin', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(json(200, { status: 'ok' }))

    await clientWith(fetchMock).getJson('health')

    const url = requestedUrl(fetchMock)
    expect(url.origin).toBe(window.location.origin)
    expect(url.pathname).toBe('/api/v1/health')
    expect(fetchMock.mock.calls[0][1]?.headers).toEqual({ Accept: 'application/json' })
  })

  test.each(['/api/v1', 'http://127.0.0.1:8000/api/v1'])(
    'a configured base URL without a trailing slash (%s) still resolves under it',
    async (baseUrl) => {
      const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(json(200, { status: 'ok' }))

      const client = createApiClient({ baseUrl, fetch: fetchMock })
      await client.getJson('health')

      expect(client.baseUrl).toBe(`${baseUrl}/`)
      expect(requestedUrl(fetchMock).pathname).toBe('/api/v1/health')
    },
  )

  test('a configured absolute base URL is used as is', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(json(200, { status: 'ok' }))

    await clientWith(fetchMock, 'http://127.0.0.1:8000/api/v1/').getJson('health')

    expect(requestedUrl(fetchMock).href).toBe('http://127.0.0.1:8000/api/v1/health')
  })
})

describe('requests', () => {
  test('query values are encoded and empty ones are left out', async () => {
    const page: ListResponse<{ customer_id: string }> = { items: [], total: 0, limit: 20, offset: 0 }
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(json(200, page))

    const result = await clientWith(fetchMock).getJson<ListResponse<{ customer_id: string }>>('customers', {
      query: { q: 'West Quay & Co', limit: 20, offset: 0, site: '', extra: undefined, other: null },
    })

    expect(result).toEqual(page)
    expect(requestedUrl(fetchMock).search).toBe('?q=West+Quay+%26+Co&limit=20&offset=0')
  })

  test('record IDs are encoded as one path segment', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(json(200, {}))

    await clientWith(fetchMock).getJson(`devices/${pathSegment('LT/1042?x')}`)

    expect(requestedUrl(fetchMock).pathname).toBe('/api/v1/devices/LT%2F1042%3Fx')
  })

  test.each(['/customers', '../health', 'devices/../../x', 'https://evil.example/api', 'a\\b'])(
    'rejects the path %s',
    async (path) => {
      const fetchMock = vi.fn<typeof fetch>()

      await expect(clientWith(fetchMock).getJson(path)).rejects.toBeInstanceOf(TypeError)
      expect(fetchMock).not.toHaveBeenCalled()
    },
  )

  test('getBlob returns the body and sends the requested Accept header', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
      new Response('%PDF-1.7', { status: 200, headers: { 'Content-Type': 'application/pdf' } }),
    )

    const blob = await clientWith(fetchMock).getBlob('agreements/AGR-1/pdf', 'application/pdf')

    expect(await blob.text()).toBe('%PDF-1.7')
    expect(fetchMock.mock.calls[0][1]?.headers).toEqual({ Accept: 'application/pdf' })
  })
})

describe('errors', () => {
  test.each([
    [404, 'not-found'],
    [400, 'validation'],
    [422, 'validation'],
    [500, 'server'],
    [503, 'server'],
    [418, 'unexpected-status'],
  ] as const)('HTTP %i is reported as %s with the FastAPI detail', async (status, kind) => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(json(status, { detail: 'Device not found' }))

    const error = await failure(clientWith(fetchMock).getJson('devices/LT-9999'))

    expect(isApiError(error, kind)).toBe(true)
    expect((error as ApiError).status).toBe(status)
    expect((error as ApiError).detail).toBe('Device not found')
  })

  test('an error body that is not JSON still gives the status', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(new Response('<h1>502 Bad Gateway</h1>', { status: 502 }))

    const error = await failure(clientWith(fetchMock).getJson('health'))

    expect(isApiError(error, 'server')).toBe(true)
    expect((error as ApiError).detail).toBeUndefined()
  })

  test('an unreachable API is a network error', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockRejectedValue(new TypeError('Failed to fetch'))

    expect(isApiError(await failure(clientWith(fetchMock).getJson('health')), 'network')).toBe(true)
  })

  test.each([
    ['not JSON', new Response('<html>', { status: 200 })],
    ['JSON null', json(200, null)],
  ])('a success response that is %s is an invalid response', async (_, response) => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(response)

    expect(isApiError(await failure(clientWith(fetchMock).getJson('health')), 'invalid-response')).toBe(true)
  })

  test('a request slower than the timeout is a timeout error', async () => {
    const fetchMock = vi.fn<typeof fetch>((_, init) => new Promise<Response>((_resolve, reject) => {
      init?.signal?.addEventListener('abort', () => reject(init.signal?.reason))
    }))

    const error = await failure(clientWith(fetchMock, '/api/v1/', 20).getJson('health'))

    expect(isApiError(error, 'timeout')).toBe(true)
  })
})

// An error response whose body never finishes; reading it fails once the request signal aborts.
function stalledErrorResponse(status: number, signal: AbortSignal | null | undefined): Response {
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      signal?.addEventListener('abort', () => controller.error(signal.reason))
    },
  })
  return new Response(body, { status, headers: { 'Content-Type': 'application/json' } })
}

describe('errors while reading an error response', () => {
  test('a caller abort while reading a 503 body is an AbortError, not a server error', async () => {
    const fetchMock = vi.fn<typeof fetch>((_, init) => Promise.resolve(stalledErrorResponse(503, init?.signal)))
    const controller = new AbortController()

    const request = clientWith(fetchMock).getJson('health', { signal: controller.signal })
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalled())
    controller.abort()
    const error = await failure(request)

    expect(isAbortError(error)).toBe(true)
    expect(isApiError(error)).toBe(false)
  })

  test('a timeout while reading a 503 body is a timeout, not a server error', async () => {
    const fetchMock = vi.fn<typeof fetch>((_, init) => Promise.resolve(stalledErrorResponse(503, init?.signal)))

    const error = await failure(clientWith(fetchMock, '/api/v1/', 20).getJson('health'))

    expect(isApiError(error, 'timeout')).toBe(true)
  })
})

describe('cancellation', () => {
  test('a caller abort rejects with an AbortError, not an ApiError', async () => {
    const fetchMock = vi.fn<typeof fetch>((_, init) => new Promise<Response>((_resolve, reject) => {
      init?.signal?.addEventListener('abort', () => reject(init.signal?.reason))
    }))
    const controller = new AbortController()

    const request = clientWith(fetchMock).getJson('customers', { signal: controller.signal })
    controller.abort()
    const error = await failure(request)

    expect(isAbortError(error)).toBe(true)
    expect(isApiError(error)).toBe(false)
  })

  test('an already aborted signal is passed to fetch', async () => {
    const fetchMock = vi.fn<typeof fetch>((_, init) =>
      init?.signal?.aborted ? Promise.reject(init.signal.reason) : Promise.resolve(json(200, {})),
    )
    const controller = new AbortController()
    controller.abort()

    expect(isAbortError(await failure(clientWith(fetchMock).getJson('health', { signal: controller.signal })))).toBe(true)
  })
})
