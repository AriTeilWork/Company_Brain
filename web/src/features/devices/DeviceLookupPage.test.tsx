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

const tickets = {
  'HD-230': {
    ticket_id: 'HD-230',
    customer_id: 'CUST-002',
    device_id: 'LT-1042',
    opened_at: '2026-11-20T17:30:00+02:00',
    title: 'Laptop fails on Friday evening',
    status: 'open',
    description: 'Laptop stays off with an approved charger connected directly.',
    resolution: null,
  },
  'HD-218': {
    ticket_id: 'HD-218',
    customer_id: 'CUST-002',
    device_id: 'LT-1042',
    opened_at: '2026-11-13T14:05:00+02:00',
    title: 'Laptop will not start',
    status: 'resolved',
    description: 'No startup screen and no charging light when docked.',
    resolution: 'Tested with an approved charger directly.',
  },
}

function ticketSummary(ticket: (typeof tickets)[keyof typeof tickets]) {
  const { description: _description, resolution: _resolution, ...summary } = ticket
  return summary
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

let fetchMock: ReturnType<typeof vi.fn<typeof fetch>>

/** Answers each request by its (still encoded) path. */
function route(handlers: Record<string, () => Response | Promise<Response>>) {
  fetchMock.mockImplementation(async (input) => {
    const path = new URL(String(input)).pathname
    const handler =
      handlers[path] ??
      (/^\/api\/v1\/devices\/[^/]+\/tickets$/.test(path)
        ? () => ticketHistory([])
        : undefined)
    if (!handler) throw new Error(`Unexpected request ${path}`)
    return handler()
  })
}

function requestedPaths(): string[] {
  return fetchMock.mock.calls.map(([input]) => new URL(String(input)).pathname)
}

function ticketHistory(items: unknown[]) {
  return json({ items, total: items.length, limit: 100, offset: 0 })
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
    expect(requestedPaths()).toContain('/api/v1/devices/LT-1042')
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

  test('LT-1042 lists its tickets newest first and opens shared ticket details', async () => {
    route({
      '/api/v1/devices/LT-1042': () => json(lt1042),
      '/api/v1/devices/LT-1042/tickets': () => ticketHistory([ticketSummary(tickets['HD-230']), ticketSummary(tickets['HD-218'])]),
      '/api/v1/tickets/HD-218': () => json(tickets['HD-218']),
    })
    renderAt('/devices/LT-1042')

    const rows = await screen.findAllByRole('button', { name: /^HD-/ })
    expect(rows.map((row) => row.textContent)).toEqual([
      expect.stringContaining('HD-230 · Laptop fails on Friday evening'),
      expect.stringContaining('HD-218 · Laptop will not start'),
    ])
    expect(requestedPaths()).toContain('/api/v1/devices/LT-1042/tickets')

    fireEvent.click(rows[1])

    expect(await screen.findByText('No startup screen and no charging light when docked.')).toBeTruthy()
    expect(screen.getByText('Tested with an approved charger directly.')).toBeTruthy()
    expect(screen.getByRole('link', { name: 'CUST-002' }).getAttribute('href')).toBe('/customers/CUST-002')
    expect(screen.getByRole('link', { name: 'LT-1042' }).getAttribute('href')).toBe('/devices/LT-1042')
  })

  test('device ticket history handles errors, retry, and empty results independently', async () => {
    let historyCalls = 0
    route({
      '/api/v1/devices/LT-1042': () => json(lt1042),
      '/api/v1/devices/LT-1042/tickets': () =>
        ++historyCalls === 1 ? json({ detail: 'boom' }, 500) : ticketHistory([]),
    })
    renderAt('/devices/LT-1042')

    expect(await screen.findByText('The ticket service encountered an error. Try again later.')).toBeTruthy()
    expect(screen.getByText('PF4K2X91')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))

    expect(await screen.findByText('No tickets are recorded for this laptop.')).toBeTruthy()
    expect(screen.getByText('PF4K2X91')).toBeTruthy()
    expect(requestedPaths().filter((path) => path === '/api/v1/devices/LT-1042')).toHaveLength(1)
  })

  test('switching devices clears the old ticket list and selected ticket', async () => {
    let releaseNewHistory: () => void = () => {}
    const newHistoryReady = new Promise<void>((resolve) => {
      releaseNewHistory = resolve
    })
    route({
      '/api/v1/devices/LT-1042': () => json(lt1042),
      '/api/v1/devices/LT-1042/tickets': () => ticketHistory([ticketSummary(tickets['HD-230'])]),
      '/api/v1/tickets/HD-230': () => json(tickets['HD-230']),
      '/api/v1/devices/LT-2001': () => json({ ...lt1042, device_id: 'LT-2001' }),
      '/api/v1/devices/LT-2001/tickets': () =>
        newHistoryReady.then(() =>
          ticketHistory([{ ...ticketSummary(tickets['HD-218']), ticket_id: 'HD-200' }]),
        ),
    })
    renderAt('/devices/LT-1042')

    fireEvent.click(await screen.findByRole('button', { name: /HD-230/ }))
    expect(await screen.findByText('Unresolved')).toBeTruthy()

    lookUp('LT-2001')

    expect(screen.queryByRole('button', { name: /HD-230/ })).toBeNull()
    expect(screen.queryByRole('article')).toBeNull()
    expect(await screen.findByText('Loading tickets…')).toBeTruthy()

    releaseNewHistory()
    expect(await screen.findByRole('button', { name: /HD-200/ })).toBeTruthy()
    expect(screen.queryByRole('button', { name: /HD-230/ })).toBeNull()
    expect(screen.queryByRole('article')).toBeNull()
  })

  test('device IDs are URL-encoded as one path segment', async () => {
    route({ '/api/v1/devices/LT%2F9%20%231': () => json({ ...lt1042, device_id: 'LT/9 #1' }) })
    renderAt('/devices')

    lookUp('LT/9 #1')

    expect(await screen.findByText('LT/9 #1')).toBeTruthy()
    expect(requestedPaths()).toContain('/api/v1/devices/LT%2F9%20%231')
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
