import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest'
import { AppRoutes } from '../../App.tsx'

const westQuay = {
  customer_id: 'CUST-002',
  organisation_name: 'West Quay Accounting',
  support_email: 'it@westquay.example',
  site: 'Central Office',
}

const harbour = {
  customer_id: 'CUST-001',
  organisation_name: 'Harbour Dental',
  support_email: 'it@harbour.example',
  site: 'Main Clinic',
}

function laptop(device_id: string, status = 'in_use') {
  return {
    device_id,
    manufacturer: 'Lenovo',
    model: 'ThinkPad T14',
    serial_number: `SN-${device_id}`,
    operating_system: 'Windows 11 Pro',
    site: 'Central Office',
    status,
  }
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function devices(items: unknown[], total = items.length) {
  return json({ items, total, limit: 100, offset: 0 })
}

function agreement(agreement_id: string, title: string, valid_from: string, valid_until: string) {
  return {
    agreement_id,
    customer_id: 'CUST-002',
    title,
    support_plan: 'Premium',
    valid_from,
    valid_until,
    pdf_url: `/api/v1/agreements/${agreement_id}/pdf`,
  }
}

function agreements(items: unknown[], total = items.length) {
  return json({ items, total, limit: 100, offset: 0 })
}

const notFound = () => json({ detail: 'Customer not found' }, 404)

let fetchMock: ReturnType<typeof vi.fn<typeof fetch>>

/**
 * Answers each request by its path, so the parallel requests can arrive in any order.
 * Agreements and tickets default to an empty list.
 */
function route(handlers: Record<string, () => Response | Promise<Response>>) {
  fetchMock.mockImplementation(async (input) => {
    const path = new URL(String(input)).pathname
    const handler =
      handlers[path] ??
      (/^\/api\/v1\/customers\/[^/]+\/(agreements|tickets)$/.test(path) ? () => agreements([]) : undefined)
    if (!handler) throw new Error(`Unexpected request ${path}`)
    return handler()
  })
}

function requestedUrls(): URL[] {
  return fetchMock.mock.calls.map(([input]) => new URL(String(input)))
}

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppRoutes />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  fetchMock = vi.fn<typeof fetch>()
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('customer details', () => {
  test('CUST-002 shows West Quay Accounting and its registered laptops', async () => {
    route({
      '/api/v1/customers/CUST-002': () => json(westQuay),
      '/api/v1/customers/CUST-002/devices': () => devices([laptop('LT-1042'), laptop('LT-1043', 'in_repair')]),
      '/api/v1/customers/CUST-002/agreements': () =>
        agreements([
          agreement('AGR-002-2026B', 'Premium IT support', '2026-10-01', '2027-09-30'),
          agreement('AGR-002-2026A', 'Business IT support', '2026-01-01', '2026-09-30'),
        ]),
    })
    renderAt('/customers/CUST-002')

    expect(await screen.findByText('West Quay Accounting')).toBeTruthy()
    expect(screen.getByText('CUST-002')).toBeTruthy()
    expect(screen.getByRole('link', { name: 'it@westquay.example' }).getAttribute('href')).toBe(
      'mailto:it@westquay.example',
    )
    expect(screen.getByText('Central Office')).toBeTruthy()
    expect(await screen.findByText('LT-1042')).toBeTruthy()
    expect(screen.getByText('Lenovo ThinkPad T14 · in repair')).toBeTruthy()

    const devicesUrl = requestedUrls().find((url) => url.pathname.endsWith('/devices'))
    expect(devicesUrl?.searchParams.get('limit')).toBe('100')

    const agreementsUrl = requestedUrls().find((url) => url.pathname.endsWith('/agreements'))
    expect(agreementsUrl?.pathname).toBe('/api/v1/customers/CUST-002/agreements')
    expect(agreementsUrl?.searchParams.get('limit')).toBe('100')
    expect(await screen.findByText('Premium IT support')).toBeTruthy()
    expect(screen.getByText('AGR-002-2026B · Premium')).toBeTruthy()
    expect(screen.getByText('Valid 2026-10-01 – 2027-09-30 (inclusive)')).toBeTruthy()
    const pdfLinks = screen.getAllByRole('link', { name: /Open PDF for/ })
    expect(pdfLinks.map((link) => new URL(link.getAttribute('href')!).pathname)).toEqual([
      '/api/v1/agreements/AGR-002-2026B/pdf',
      '/api/v1/agreements/AGR-002-2026A/pdf',
    ])
    expect(pdfLinks[0].getAttribute('target')).toBe('_blank')
  })

  test('a laptop link opens the route for that exact device ID', async () => {
    route({
      '/api/v1/customers/CUST%207': () => json({ ...westQuay, customer_id: 'CUST 7' }),
      '/api/v1/customers/CUST%207/devices': () => devices([laptop('LT/9 #1')]),
      '/api/v1/devices/LT%2F9%20%231': () =>
        json({ ...laptop('LT/9 #1'), customer: { customer_id: 'CUST 7', organisation_name: 'West Quay Accounting' } }),
    })
    renderAt('/customers/CUST%207')

    const link = await screen.findByRole('link', { name: /LT\/9 #1/ })
    expect(link.getAttribute('href')).toBe('/devices/LT%2F9%20%231')
    expect(requestedUrls()[0].href).toContain('/api/v1/customers/CUST%207')

    fireEvent.click(link)
    expect(await screen.findByText('SN-LT/9 #1')).toBeTruthy()
    expect(screen.getByRole('heading', { level: 2, name: 'Device details' })).toBeTruthy()
  })

  test('back returns to the search the customer was opened from', async () => {
    route({
      '/api/v1/customers': () => json({ items: [westQuay], total: 1, limit: 20, offset: 0 }),
      '/api/v1/customers/CUST-002': () => json(westQuay),
      '/api/v1/customers/CUST-002/devices': () => devices([]),
    })
    renderAt('/customers?q=West')
    fireEvent.click(await screen.findByRole('link', { name: /West Quay Accounting/ }))

    expect(screen.getByRole('link', { name: 'Back to customer search' }).getAttribute('href')).toBe('/customers?q=West')
  })

  test('a customer without laptops says so', async () => {
    route({
      '/api/v1/customers/CUST-002': () => json(westQuay),
      '/api/v1/customers/CUST-002/devices': () => devices([]),
    })
    renderAt('/customers/CUST-002')

    expect(await screen.findByText('No laptops are registered to this customer.')).toBeTruthy()
  })

  test('a customer without agreements shows an empty state', async () => {
    route({
      '/api/v1/customers/CUST-002': () => json(westQuay),
      '/api/v1/customers/CUST-002/devices': () => devices([]),
      '/api/v1/customers/CUST-002/agreements': () => agreements([]),
    })
    renderAt('/customers/CUST-002')

    expect(await screen.findByText('No support agreements are registered to this customer.')).toBeTruthy()
  })

  test('an unknown customer shows not found and no laptop section', async () => {
    route({
      '/api/v1/customers/CUST-404': notFound,
      '/api/v1/customers/CUST-404/devices': notFound,
    })
    renderAt('/customers/CUST-404')

    expect(await screen.findByText(/was not found/)).toBeTruthy()
    expect(screen.queryByRole('heading', { name: 'Registered laptops' })).toBeNull()
  })

  test('a failure loading laptops keeps the customer details and can be retried', async () => {
    let deviceCalls = 0
    route({
      '/api/v1/customers/CUST-002': () => json(westQuay),
      '/api/v1/customers/CUST-002/devices': () =>
        ++deviceCalls === 1 ? json({ detail: 'boom' }, 500) : devices([laptop('LT-1042')]),
    })
    renderAt('/customers/CUST-002')

    expect(await screen.findByText('The laptop service encountered an error. Try again later.')).toBeTruthy()
    expect(screen.getByText('West Quay Accounting')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))

    expect(await screen.findByText('LT-1042')).toBeTruthy()
    expect(screen.getByText('West Quay Accounting')).toBeTruthy()
    // Retrying laptops does not reload the customer.
    expect(requestedUrls().filter((url) => url.pathname === '/api/v1/customers/CUST-002')).toHaveLength(1)
  })

  test('agreement errors and retry are independent of customer and laptop data', async () => {
    let agreementCalls = 0
    route({
      '/api/v1/customers/CUST-002': () => json(westQuay),
      '/api/v1/customers/CUST-002/devices': () => devices([laptop('LT-1042')]),
      '/api/v1/customers/CUST-002/agreements': () =>
        ++agreementCalls === 1
          ? json({ detail: 'boom' }, 500)
          : agreements([agreement('AGR-002-2026B', 'Premium IT support', '2026-10-01', '2027-09-30')]),
    })
    renderAt('/customers/CUST-002')

    expect(await screen.findByText('The agreement service encountered an error. Try again later.')).toBeTruthy()
    expect(screen.getByText('West Quay Accounting')).toBeTruthy()
    expect(screen.getByText('LT-1042')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))

    expect(await screen.findByText('Premium IT support')).toBeTruthy()
    expect(screen.getByText('West Quay Accounting')).toBeTruthy()
    expect(screen.getByText('LT-1042')).toBeTruthy()
    expect(requestedUrls().filter((url) => url.pathname === '/api/v1/customers/CUST-002')).toHaveLength(1)
    expect(requestedUrls().filter((url) => url.pathname.endsWith('/devices'))).toHaveLength(1)
    expect(requestedUrls().filter((url) => url.pathname.endsWith('/agreements'))).toHaveLength(2)
  })

  test('a failure loading the customer shows an error with retry', async () => {
    let customerCalls = 0
    route({
      '/api/v1/customers/CUST-002': () => (++customerCalls === 1 ? json({ detail: 'boom' }, 503) : json(westQuay)),
      '/api/v1/customers/CUST-002/devices': () => devices([laptop('LT-1042')]),
    })
    renderAt('/customers/CUST-002')

    expect(await screen.findByText('The customer service encountered an error. Try again later.')).toBeTruthy()
    expect(screen.getByText('LT-1042')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('West Quay Accounting')).toBeTruthy()
  })

  test('changing customers clears the old data while the new record loads', async () => {
    let releaseHarbour: () => void = () => {}
    const harbourReady = new Promise<void>((resolve) => {
      releaseHarbour = resolve
    })
    route({
      '/api/v1/customers': () => json({ items: [harbour], total: 1, limit: 20, offset: 0 }),
      '/api/v1/customers/CUST-002': () => json(westQuay),
      '/api/v1/customers/CUST-002/devices': () => devices([laptop('LT-1042')]),
      '/api/v1/customers/CUST-001': () => harbourReady.then(() => json(harbour)),
      '/api/v1/customers/CUST-001/devices': () => harbourReady.then(() => devices([laptop('LT-2001')])),
    })
    renderAt('/customers/CUST-002')
    expect(await screen.findByText('LT-1042')).toBeTruthy()

    await openCustomerFromSearch('Harbour', /Harbour Dental/)

    expect(screen.getByText('Loading customer…')).toBeTruthy()
    expect(screen.getByText('Loading laptops…')).toBeTruthy()
    expect(screen.queryByText('West Quay Accounting')).toBeNull()
    expect(screen.queryByText('LT-1042')).toBeNull()

    releaseHarbour()
    expect(await screen.findByText('Main Clinic')).toBeTruthy()
    expect(await screen.findByText('LT-2001')).toBeTruthy()
  })

  test('a late response for the previous customer is not shown', async () => {
    let releaseOld: () => void = () => {}
    const oldReady = new Promise<void>((resolve) => {
      releaseOld = resolve
    })
    route({
      '/api/v1/customers': () => json({ items: [harbour], total: 1, limit: 20, offset: 0 }),
      '/api/v1/customers/CUST-002': () => oldReady.then(() => json(westQuay)),
      '/api/v1/customers/CUST-002/devices': () => oldReady.then(() => devices([laptop('LT-1042')])),
      '/api/v1/customers/CUST-001': () => json(harbour),
      '/api/v1/customers/CUST-001/devices': () => devices([laptop('LT-2001')]),
    })
    renderAt('/customers/CUST-002')
    expect(screen.getByText('Loading customer…')).toBeTruthy()

    await openCustomerFromSearch('Harbour', /Harbour Dental/)
    expect(await screen.findByText('LT-2001')).toBeTruthy()

    releaseOld()
    await new Promise((resolve) => setTimeout(resolve, 0))
    expect(screen.getByText('Main Clinic')).toBeTruthy()
    expect(screen.queryByText('West Quay Accounting')).toBeNull()
    expect(screen.queryByText('LT-1042')).toBeNull()
  })

  test('a pending agreement response for a previous customer is never shown', async () => {
    let releaseOldAgreements: () => void = () => {}
    const oldAgreementsReady = new Promise<void>((resolve) => {
      releaseOldAgreements = resolve
    })
    route({
      '/api/v1/customers/CUST-002': () => json(westQuay),
      '/api/v1/customers/CUST-002/devices': () => devices([]),
      '/api/v1/customers/CUST-002/agreements': () =>
        oldAgreementsReady.then(() =>
          agreements([agreement('AGR-OLD', 'Old customer agreement', '2026-01-01', '2026-12-31')]),
        ),
      '/api/v1/customers': () => json({ items: [harbour], total: 1, limit: 20, offset: 0 }),
      '/api/v1/customers/CUST-001': () => json(harbour),
      '/api/v1/customers/CUST-001/devices': () => devices([]),
      '/api/v1/customers/CUST-001/agreements': () =>
        agreements([
          {
            ...agreement('AGR-001', 'Harbour support', '2026-01-01', '2026-12-31'),
            customer_id: 'CUST-001',
            pdf_url: '/api/v1/agreements/AGR-001/pdf',
          },
        ]),
    })
    renderAt('/customers/CUST-002')

    expect(await screen.findByText('West Quay Accounting')).toBeTruthy()
    expect(screen.getByText('Loading agreements…')).toBeTruthy()

    await openCustomerFromSearch('Harbour', /Harbour Dental/)
    expect(await screen.findByText('Harbour support')).toBeTruthy()
    expect(screen.queryByText('Old customer agreement')).toBeNull()

    releaseOldAgreements()
    await new Promise((resolve) => setTimeout(resolve, 0))
    expect(screen.getByText('Harbour support')).toBeTruthy()
    expect(screen.queryByText('Old customer agreement')).toBeNull()
    expect(screen.queryByRole('link', { name: /Open PDF for AGR-OLD/ })).toBeNull()
  })
})

/** Leaves the detail page through the back link and opens another customer from the search. */
async function openCustomerFromSearch(text: string, result: RegExp) {
  fireEvent.click(screen.getByRole('link', { name: 'Back to customer search' }))
  fireEvent.change(screen.getByLabelText('Search customers'), { target: { value: text } })
  fireEvent.click(screen.getByRole('button', { name: 'Search' }))
  fireEvent.click(await screen.findByRole('link', { name: result }))
}
