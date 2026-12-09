import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest'
import { AppRoutes } from '../../App.tsx'

const lt1042 = {
  device_id: 'LT-1042',
  manufacturer: 'Lenovo',
  model: 'ThinkPad T14 Gen 4',
  serial_number: 'PF4K2X91',
  operating_system: 'Windows 11 Pro',
  site: 'Central Office',
  status: 'in_repair',
  customer: { customer_id: 'CUST-002', organisation_name: 'West Quay Accounting' },
}

const westQuay = {
  customer_id: 'CUST-002',
  organisation_name: 'West Quay Accounting',
  support_email: 'it@westquay.example',
  site: 'Central Office',
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

let fetchMock: ReturnType<typeof vi.fn<typeof fetch>>

/** Answers each request by its (still encoded) path. */
function route(handlers: Record<string, () => Response | Promise<Response>>) {
  fetchMock.mockImplementation(async (input) => {
    const path = new URL(String(input)).pathname
    const handler = handlers[path]
    if (!handler) throw new Error(`Unexpected request ${path}`)
    return handler()
  })
}

function requestedPaths(): string[] {
  return fetchMock.mock.calls.map(([input]) => new URL(String(input)).pathname)
}

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppRoutes />
    </MemoryRouter>,
  )
}

function lookUp(id: string) {
  fireEvent.change(screen.getByLabelText('Device ID'), { target: { value: id } })
  fireEvent.click(screen.getByRole('button', { name: 'Look up' }))
}

beforeEach(() => {
  fetchMock = vi.fn<typeof fetch>()
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('device lookup', () => {
  test('starts with a prompt and sends no request', () => {
    renderAt('/devices')

    expect(screen.getByText('Enter an exact device ID, for example LT-1042.')).toBeTruthy()
    expect(fetchMock).not.toHaveBeenCalled()
  })

  test('looking up LT-1042 shows it in repair and links to CUST-002', async () => {
    route({ '/api/v1/devices/LT-1042': () => json(lt1042) })
    renderAt('/devices')

    lookUp('  LT-1042 ')

    expect(await screen.findByText('in repair')).toBeTruthy()
    expect(screen.getByText('Lenovo ThinkPad T14 Gen 4')).toBeTruthy()
    expect(screen.getByText('PF4K2X91')).toBeTruthy()
    expect(screen.getByText('Windows 11 Pro')).toBeTruthy()
    expect(screen.getByText('Central Office')).toBeTruthy()
    const customerLink = screen.getByRole('link', { name: 'West Quay Accounting' })
    expect(customerLink.getAttribute('href')).toBe('/customers/CUST-002')
    expect(requestedPaths()).toEqual(['/api/v1/devices/LT-1042'])
  })

  test('opening the customer link shows the matching customer', async () => {
    route({
      '/api/v1/devices/LT-1042': () => json(lt1042),
      '/api/v1/customers/CUST-002': () => json(westQuay),
      '/api/v1/customers/CUST-002/devices': () => json({ items: [], total: 0, limit: 100, offset: 0 }),
    })
    renderAt('/devices/LT-1042')

    fireEvent.click(await screen.findByRole('link', { name: 'West Quay Accounting' }))

    expect(await screen.findByText('it@westquay.example')).toBeTruthy()
    expect(screen.getByRole('heading', { level: 2, name: 'Customer details' })).toBeTruthy()
  })

  test('a direct route loads the device and fills in the lookup field', async () => {
    route({ '/api/v1/devices/LT-1042': () => json(lt1042) })
    renderAt('/devices/LT-1042')

    expect(screen.getByText('Looking up device…')).toBeTruthy()
    expect(await screen.findByText('PF4K2X91')).toBeTruthy()
    expect((screen.getByLabelText('Device ID') as HTMLInputElement).value).toBe('LT-1042')
  })

  test('device IDs are URL-encoded as one path segment', async () => {
    route({ '/api/v1/devices/LT%2F9%20%231': () => json({ ...lt1042, device_id: 'LT/9 #1' }) })
    renderAt('/devices')

    lookUp('LT/9 #1')

    expect(await screen.findByText('LT/9 #1')).toBeTruthy()
    expect(requestedPaths()).toEqual(['/api/v1/devices/LT%2F9%20%231'])
  })

  test('an unknown device ID shows a clear not-found state', async () => {
    route({ '/api/v1/devices/LT-9999': () => json({ detail: 'Device not found' }, 404) })
    renderAt('/devices/LT-9999')

    expect(await screen.findByText(/No device with ID/)).toBeTruthy()
    expect(screen.getByText('LT-9999')).toBeTruthy()
  })

  test('a blank lookup sends no request', () => {
    renderAt('/devices')

    lookUp('   ')

    expect(fetchMock).not.toHaveBeenCalled()
  })

  test('an API error can be retried', async () => {
    let calls = 0
    route({ '/api/v1/devices/LT-1042': () => (++calls === 1 ? json({ detail: 'boom' }, 500) : json(lt1042)) })
    renderAt('/devices/LT-1042')

    expect(await screen.findByText('The device service encountered an error. Try again later.')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))

    expect(await screen.findByText('PF4K2X91')).toBeTruthy()
  })

  test('a previous device is not left visible after a newer lookup fails', async () => {
    route({
      '/api/v1/devices/LT-1042': () => json(lt1042),
      '/api/v1/devices/LT-9999': () => json({ detail: 'Device not found' }, 404),
    })
    renderAt('/devices/LT-1042')
    expect(await screen.findByText('PF4K2X91')).toBeTruthy()

    lookUp('LT-9999')

    expect(screen.queryByText('PF4K2X91')).toBeNull()
    expect(await screen.findByText(/No device with ID/)).toBeTruthy()
    expect(screen.queryByText('PF4K2X91')).toBeNull()
    expect(screen.queryByRole('link', { name: 'West Quay Accounting' })).toBeNull()
  })

  test('a late response for an earlier lookup is not shown', async () => {
    let releaseOld: () => void = () => {}
    const oldReady = new Promise<void>((resolve) => {
      releaseOld = resolve
    })
    route({
      '/api/v1/devices/LT-1042': () => oldReady.then(() => json(lt1042)),
      '/api/v1/devices/LT-2001': () => json({ ...lt1042, device_id: 'LT-2001', serial_number: 'NEW-2001' }),
    })
    renderAt('/devices/LT-1042')

    lookUp('LT-2001')
    expect(await screen.findByText('NEW-2001')).toBeTruthy()

    releaseOld()
    await new Promise((resolve) => setTimeout(resolve, 0))
    expect(screen.queryByText('PF4K2X91')).toBeNull()
    expect(screen.getByText('NEW-2001')).toBeTruthy()
  })
})
