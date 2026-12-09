import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest'
import { AppRoutes } from '../../App.tsx'

const customers = {
  'CUST-002': {
    customer_id: 'CUST-002',
    organisation_name: 'West Quay Accounting',
    support_email: 'it@westquay.example',
    site: 'Central Office',
  },
  'CUST-003': {
    customer_id: 'CUST-003',
    organisation_name: 'North Pier Logistics',
    support_email: 'it@northpier.example',
    site: 'Warehouse',
  },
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
  'HD-223': {
    ticket_id: 'HD-223',
    customer_id: 'CUST-003',
    device_id: 'LT-1054',
    opened_at: '2026-11-18T15:30:00+02:00',
    title: 'Wi-Fi drops in meeting room',
    status: 'open',
    description: 'Connection is stable at the desk but drops in a meeting room.',
    resolution: null,
  },
  'HD-210': {
    ticket_id: 'HD-210',
    customer_id: 'CUST-003',
    device_id: null,
    opened_at: '2026-11-03T10:10:00+02:00',
    title: 'Sign-in problem after a phone change',
    status: 'resolved',
    description: 'Employee could not use their previous authentication method.',
    resolution: 'Transferred the case to the account support team.',
  },
}

type TicketId = keyof typeof tickets

function summary(id: TicketId) {
  const { description: _description, resolution: _resolution, ...rest } = tickets[id]
  return rest
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function list(items: unknown[], total = items.length) {
  return json({ items, total, limit: 100, offset: 0 })
}

const empty = () => list([])
const history: Record<string, TicketId[]> = { 'CUST-002': ['HD-230', 'HD-218'], 'CUST-003': ['HD-223', 'HD-210'] }

let fetchMock: ReturnType<typeof vi.fn<typeof fetch>>
type Handler = () => Response | Promise<Response>

/**
 * Serves the two sample customers, their (newest first) ticket histories and
 * their tickets. `overrides` replace single paths.
 */
function serve(overrides: Record<string, Handler> = {}) {
  fetchMock.mockImplementation(async (input) => {
    const path = new URL(String(input)).pathname
    if (overrides[path]) return overrides[path]()
    let match = /^\/api\/v1\/customers\/([^/]+)$/.exec(path)
    if (match && match[1] in customers) return json(customers[match[1] as keyof typeof customers])
    match = /^\/api\/v1\/customers\/([^/]+)\/tickets$/.exec(path)
    if (match && match[1] in history) return list(history[match[1]].map(summary))
    if (/^\/api\/v1\/customers\/[^/]+\/(devices|agreements)$/.test(path)) return empty()
    match = /^\/api\/v1\/tickets\/([^/]+)$/.exec(path)
    if (match && match[1] in tickets) return json(tickets[match[1] as TicketId])
    if (match) return json({ detail: 'Ticket not found' }, 404)
    throw new Error(`Unexpected request ${path}`)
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

function ticketSection() {
  return within(screen.getByRole('region', { name: 'Ticket history' }))
}

function ticketDetail() {
  return within(screen.getByRole('article'))
}

beforeEach(() => {
  fetchMock = vi.fn<typeof fetch>()
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('customer ticket history', () => {
  test('lists tickets newest first with ID, title, status and opened time', async () => {
    serve()
    renderAt('/customers/CUST-002')

    const rows = await screen.findAllByRole('button', { name: /^HD-/ })
    expect(rows.map((row) => row.textContent)).toEqual([
      expect.stringContaining('HD-230 · Laptop fails on Friday evening'),
      expect.stringContaining('HD-218 · Laptop will not start'),
    ])
    expect(rows[0].textContent).toContain('open · opened')
    expect(rows[1].textContent).toContain('resolved · opened')
    expect(rows[0].querySelector('time')?.getAttribute('dateTime')).toBe('2026-11-20T17:30:00+02:00')
    const historyUrl = fetchMock.mock.calls
      .map(([input]) => new URL(String(input)))
      .find((url) => url.pathname.endsWith('/tickets'))
    expect(historyUrl?.searchParams.get('limit')).toBe('100')
  })

  test('CUST-003 opens HD-210 with no laptop link and without a broken link', async () => {
    serve()
    renderAt('/customers/CUST-003')

    fireEvent.click(await screen.findByRole('button', { name: /HD-210/ }))

    expect(await ticketDetail().findByText('Employee could not use their previous authentication method.')).toBeTruthy()
    expect(ticketDetail().getByText('No associated laptop')).toBeTruthy()
    expect(ticketDetail().getByText('Transferred the case to the account support team.')).toBeTruthy()
    expect(ticketDetail().getByRole('heading', { name: 'Sign-in problem after a phone change' })).toBeTruthy()
    const links = ticketDetail().getAllByRole('link')
    expect(links.map((link) => link.getAttribute('href'))).toEqual(['/customers/CUST-003'])
    expect(screen.getByRole('button', { name: /HD-210/ }).getAttribute('aria-current')).toBe('true')
  })

  test('an unresolved ticket says so and links its laptop', async () => {
    serve()
    renderAt('/customers/CUST-002')

    fireEvent.click(await screen.findByRole('button', { name: /HD-230/ }))

    expect(await ticketDetail().findByText('Unresolved')).toBeTruthy()
    expect(ticketDetail().getByRole('link', { name: 'LT-1042' }).getAttribute('href')).toBe('/devices/LT-1042')
  })

  test('the selected ticket is kept in the URL, so a direct link opens it', async () => {
    serve()
    renderAt('/customers/CUST-003?ticket=HD-210')

    expect(await ticketDetail().findByText('No associated laptop')).toBeTruthy()
    expect(requestedPaths()).toContain('/api/v1/tickets/HD-210')
  })

  test('closing the ticket hides its details', async () => {
    serve()
    renderAt('/customers/CUST-003?ticket=HD-210')
    expect(await ticketDetail().findByText('No associated laptop')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Close ticket' }))

    expect(screen.queryByRole('article')).toBeNull()
  })

  test('selecting a ticket keeps the way back to the customer search', async () => {
    serve({ '/api/v1/customers': () => list([customers['CUST-003']]) })
    renderAt('/customers?q=North')
    fireEvent.click(await screen.findByRole('link', { name: /North Pier Logistics/ }))

    fireEvent.click(await screen.findByRole('button', { name: /HD-210/ }))
    await ticketDetail().findByText('No associated laptop')

    expect(screen.getByRole('link', { name: 'Back to customer search' }).getAttribute('href')).toBe('/customers?q=North')
  })

  test('a ticket of another customer is not shown under this customer', async () => {
    serve()
    renderAt('/customers/CUST-003?ticket=HD-230')

    expect(await ticketDetail().findByText(/was not found in this customer/)).toBeTruthy()
    expect(screen.queryByText('Laptop stays off with an approved charger connected directly.')).toBeNull()
  })

  test('an unknown ticket ID shows not found', async () => {
    serve()
    renderAt('/customers/CUST-003?ticket=HD-999')

    expect(await ticketDetail().findByText(/HD-999/)).toBeTruthy()
    expect(ticketDetail().getByText(/was not found/)).toBeTruthy()
  })

  test('a customer without tickets shows an empty state', async () => {
    serve({ '/api/v1/customers/CUST-002/tickets': empty })
    renderAt('/customers/CUST-002')

    expect(await screen.findByText('No tickets are recorded for this customer.')).toBeTruthy()
  })

  test('ticket history errors can be retried without hiding the customer', async () => {
    let calls = 0
    serve({
      '/api/v1/customers/CUST-002/tickets': () =>
        ++calls === 1 ? json({ detail: 'boom' }, 500) : list(history['CUST-002'].map(summary)),
    })
    renderAt('/customers/CUST-002')

    expect(await screen.findByText('The ticket service encountered an error. Try again later.')).toBeTruthy()
    expect(screen.getByText('West Quay Accounting')).toBeTruthy()

    fireEvent.click(ticketSection().getByRole('button', { name: 'Retry' }))

    expect(await screen.findByRole('button', { name: /HD-230/ })).toBeTruthy()
  })

  test('ticket detail errors can be retried', async () => {
    let calls = 0
    serve({
      '/api/v1/tickets/HD-210': () => (++calls === 1 ? json({ detail: 'boom' }, 503) : json(tickets['HD-210'])),
    })
    renderAt('/customers/CUST-003?ticket=HD-210')

    expect(await ticketDetail().findByText('The ticket service encountered an error. Try again later.')).toBeTruthy()
    fireEvent.click(ticketDetail().getByRole('button', { name: 'Retry' }))

    expect(await ticketDetail().findByText('No associated laptop')).toBeTruthy()
  })

  test('changing customers clears the previous ticket list and selected ticket', async () => {
    let releaseOther: () => void = () => {}
    const otherReady = new Promise<void>((resolve) => {
      releaseOther = resolve
    })
    serve({
      '/api/v1/customers': () => list([customers['CUST-003']]),
      '/api/v1/customers/CUST-003/tickets': () => otherReady.then(() => list(history['CUST-003'].map(summary))),
    })
    renderAt('/customers/CUST-002?ticket=HD-230')
    expect(await ticketDetail().findByText('Unresolved')).toBeTruthy()

    fireEvent.click(screen.getByRole('link', { name: 'Back to customer search' }))
    fireEvent.change(screen.getByLabelText('Search customers'), { target: { value: 'North' } })
    fireEvent.click(screen.getByRole('button', { name: 'Search' }))
    fireEvent.click(await screen.findByRole('link', { name: /North Pier Logistics/ }))

    expect(await screen.findByText('Loading tickets…')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /HD-230/ })).toBeNull()
    expect(screen.queryByRole('article')).toBeNull()

    releaseOther()
    expect(await screen.findByRole('button', { name: /HD-210/ })).toBeTruthy()
    expect(screen.queryByRole('button', { name: /HD-230/ })).toBeNull()
  })

  test('ticket IDs are URL-encoded as one path segment', async () => {
    serve({
      '/api/v1/customers/CUST-002/tickets': () => list([{ ...summary('HD-230'), ticket_id: 'HD/7 #1' }]),
      '/api/v1/tickets/HD%2F7%20%231': () => json({ ...tickets['HD-230'], ticket_id: 'HD/7 #1' }),
    })
    renderAt('/customers/CUST-002')

    fireEvent.click(await screen.findByRole('button', { name: /HD\/7 #1/ }))

    expect(await ticketDetail().findByText('HD/7 #1')).toBeTruthy()
    expect(requestedPaths()).toContain('/api/v1/tickets/HD%2F7%20%231')
  })
})
