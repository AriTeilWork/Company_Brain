import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, test, vi } from 'vitest'
import { AppRoutes } from './App.tsx'
import type { CustomerAgreement, CustomerSummary, DeviceDetail, GuideDetail, TicketDetail, TicketSummary } from './api/index.ts'

// Sample records from the course dataset, in the form returned by /api/v1.
const customer = {
  customer_id: 'CUST-002',
  organisation_name: 'West Quay Accounting',
  site: 'Central Office',
  support_email: 'it@westquay.example',
} satisfies CustomerSummary

const laptop = {
  device_id: 'LT-1042',
  manufacturer: 'Dell',
  model: 'Latitude 5450',
  serial_number: 'EI-SAMPLE-1042',
  operating_system: 'Windows 11 Pro',
  site: 'Central Office',
  status: 'in_repair',
}

const device = {
  ...laptop,
  customer: {
    customer_id: customer.customer_id,
    organisation_name: customer.organisation_name,
  },
} satisfies DeviceDetail

const agreement = {
  agreement_id: 'AGR-002-2026B',
  customer_id: customer.customer_id,
  title: 'Premium IT support',
  support_plan: 'Premium',
  valid_from: '2026-10-01',
  valid_until: '2027-09-30',
  pdf_url: '/api/v1/agreements/AGR-002-2026B/pdf',
} satisfies CustomerAgreement

const ticketSummary = {
  ticket_id: 'HD-230',
  customer_id: customer.customer_id,
  device_id: laptop.device_id,
  opened_at: '2026-11-20T15:30:00Z',
  title: 'Laptop fails on Friday evening',
  status: 'open',
} satisfies TicketSummary

const otherDeviceTicket = {
  ticket_id: 'HD-214',
  customer_id: customer.customer_id,
  device_id: 'LT-1043',
  opened_at: '2026-11-09T11:20:00Z',
  title: 'USB-C dock disconnects',
  status: 'resolved',
} satisfies TicketSummary

const ticket = {
  ...ticketSummary,
  description:
    'Laptop stays off with an approved charger connected directly. Customer needs a loan laptop for Monday morning. No loan unit has been allocated.',
  resolution: null,
} satisfies TicketDetail

const loanGuide = {
  guide_id: 'GUIDE-101',
  title: 'Loan device policy',
  version: '2.0',
  effective_from: '2026-11-16',
  effective_until: null,
}

const loanGuideDetail = {
  ...loanGuide,
  markdown_body: [
    '## Eligibility and stock',
    'Check the current support agreement before offering a loan laptop. Confirm stock with the Service Desk or duty technician before promising a unit. An inventory snapshot shows the last recorded status.',
    '## After hours',
    'Follow the [after-hours procedure](/api/v1/guides/GUIDE-103).',
  ].join('\n\n'),
} satisfies GuideDetail

const afterHoursGuide = {
  guide_id: 'GUIDE-103',
  title: 'After-hours support',
  version: '1.0',
  effective_from: '2026-10-01',
  effective_until: null,
  markdown_body: [
    '## Check the agreement',
    'The current customer agreement determines which requests qualify for duty technician handling.',
    '## Escalate eligible cases',
    'Use the internal duty queue.',
  ].join('\n\n'),
} satisfies GuideDetail

function page(items: unknown[], limit = 100) {
  return { items, total: items.length, limit, offset: 0 }
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

test('the technician follows LT-1042 through its agreement, ticket history and support guides', async () => {
  const responses = new Map<string, unknown>([
    ['/api/v1/devices/LT-1042', device],
    ['/api/v1/devices/LT-1042/tickets', page([ticketSummary])],
    ['/api/v1/customers/CUST-002', customer],
    ['/api/v1/customers/CUST-002/devices', page([laptop])],
    ['/api/v1/customers/CUST-002/agreements', page([agreement])],
    ['/api/v1/customers/CUST-002/tickets', page([ticketSummary, otherDeviceTicket])],
    ['/api/v1/tickets/HD-230', ticket],
    ['/api/v1/guides?q=loan', page([loanGuide], 20)],
    ['/api/v1/guides/GUIDE-101', loanGuideDetail],
    ['/api/v1/guides/GUIDE-103', afterHoursGuide],
  ])
  const unexpectedRequests: string[] = []
  const fetchMock = vi.fn<typeof fetch>(async (input) => {
    const url = new URL(String(input))
    const query = url.searchParams.get('q')
    const key = query === null ? url.pathname : url.pathname + '?q=' + query
    if (!responses.has(key) || url.origin !== window.location.origin) {
      unexpectedRequests.push(url.href)
      return Response.json({ detail: 'Unexpected request' }, { status: 404 })
    }
    return Response.json(responses.get(key))
  })
  vi.stubGlobal('fetch', fetchMock)

  render(
    <MemoryRouter initialEntries={['/']}>
      <AppRoutes />
    </MemoryRouter>,
  )

  fireEvent.change(screen.getByRole('searchbox', { name: 'Device ID' }), { target: { value: 'LT-1042' } })
  fireEvent.click(screen.getByRole('button', { name: 'Look up' }))
  fireEvent.click(await screen.findByRole('link', { name: 'West Quay Accounting' }))

  const customerDetails = within(screen.getByRole('region', { name: 'Customer details' }))
  expect(await customerDetails.findByText('CUST-002')).toBeTruthy()

  const agreements = within(screen.getByRole('region', { name: 'Support agreements' }))
  const pdf = await agreements.findByRole('link', { name: 'Open PDF for AGR-002-2026B' })
  expect(pdf.getAttribute('href')).toBe(window.location.origin + agreement.pdf_url)
  expect(pdf.getAttribute('target')).toBe('_blank')
  expect(agreements.getByText('Valid 2026-10-01 – 2027-09-30 (inclusive)')).toBeTruthy()

  expect(await screen.findByRole('button', { name: /^HD-214/ })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: /^HD-230/ }))
  const customerTicket = await screen.findByRole('article', { name: ticket.title })
  expect(within(customerTicket).getByText(ticket.description)).toBeTruthy()
  expect(within(customerTicket).getByText('Unresolved')).toBeTruthy()
  const customerTicketText = customerTicket.textContent

  fireEvent.click(within(customerTicket).getByRole('link', { name: 'LT-1042' }))
  fireEvent.click(await screen.findByRole('button', { name: /^HD-230/ }))
  expect(screen.queryByRole('button', { name: /^HD-214/ })).toBeNull()
  const deviceTicket = await screen.findByRole('article', { name: ticket.title })
  expect(deviceTicket.textContent).toBe(customerTicketText)
  const detailRequests = fetchMock.mock.calls.filter(
    ([input]) => new URL(String(input)).pathname === '/api/v1/tickets/HD-230',
  )
  expect(detailRequests).toHaveLength(2)

  fireEvent.click(screen.getByRole('link', { name: 'Support guides' }))
  fireEvent.change(screen.getByRole('searchbox', { name: 'Search support guides' }), { target: { value: 'loan' } })
  fireEvent.click(screen.getByRole('button', { name: 'Search' }))
  fireEvent.click(await screen.findByRole('link', { name: /^Loan device policy/ }))

  const guide = within(screen.getByRole('region', { name: 'Guide details' }))
  expect(await guide.findByRole('heading', { name: 'Eligibility and stock' })).toBeTruthy()
  expect(guide.getByText(/confirm stock with the Service Desk or duty technician before promising a unit/i)).toBeTruthy()
  expect(guide.getByText(/an inventory snapshot shows the last recorded status/i)).toBeTruthy()

  fireEvent.click(guide.getByRole('link', { name: 'after-hours procedure' }))
  expect(await guide.findByRole('heading', { level: 2, name: 'After-hours support' })).toBeTruthy()
  expect(guide.getByText('Use the internal duty queue.')).toBeTruthy()
  expect(unexpectedRequests).toEqual([])
})
