import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { AppRoutes } from '../../App.tsx'

const jobId = 'c8be09f3-0ff4-4601-8c75-ea09d1ed0259'
const question = 'Does LT-1042 qualify for a loan laptop?'
const job = { job_id: jobId, poll_token: 'sample-token' }
const guideSource = {
  passage_id: 'guide:GUIDE-101:2.0:eligibility-and-stock',
  source_id: 'GUIDE-101',
  kind: 'guide',
  version: '2.0',
  heading: 'Eligibility and stock',
  heading_anchor: 'eligibility-and-stock',
  source_url: '/api/v1/guides/GUIDE-101?version=2.0#eligibility-and-stock',
}
const agreementSource = {
  passage_id: 'agreement:AGR-002-2026B:2',
  source_id: 'AGR-002-2026B',
  kind: 'agreement',
  page_number: 2,
  source_url: '/api/v1/agreements/AGR-002-2026B/pdf#page=2',
}
const inventorySource = {
  passage_id: 'inventory:LOAN-301:2026-11-20T15:45:00+02:00',
  source_id: 'LOAN-301',
  kind: 'inventory',
  source_timestamp: '2026-11-20T15:45:00+02:00',
  source_url: '/api/v1/loan-inventory/LOAN-301',
}
const ticketSource = {
  passage_id: 'ticket:HD-218',
  source_id: 'HD-218',
  kind: 'ticket',
  source_url: '/api/v1/tickets/HD-218',
}

let fetchMock: ReturnType<typeof vi.fn<typeof fetch>>

beforeEach(() => {
  fetchMock = vi.fn<typeof fetch>()
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

function renderAt(path = '/ask') {
  return render(<MemoryRouter initialEntries={[path]}><AppRoutes /></MemoryRouter>)
}

function submit(value = question) {
  fireEvent.change(screen.getByRole('textbox', { name: 'Question for Company Brain' }), { target: { value } })
  fireEvent.click(screen.getByRole('button', { name: 'Ask' }))
}

test('opens Ask, submits the trimmed question, and polls with the job token until grounded sources appear', async () => {
  vi.useFakeTimers()
  fetchMock.mockResolvedValueOnce(Response.json(job, { status: 202 }))
    .mockResolvedValueOnce(Response.json({ job_id: jobId, status: 'queued' }))
    .mockResolvedValueOnce(Response.json({ job_id: jobId, status: 'running' }))
    .mockResolvedValueOnce(Response.json({
      job_id: jobId,
      status: 'answered',
      answer: 'Confirm stock with the duty technician before promising a unit.',
      sources: [guideSource, agreementSource, inventorySource, ticketSource],
    }))

  renderAt('/devices')
  fireEvent.click(screen.getByRole('link', { name: 'Ask' }))
  expect(screen.getByRole('heading', { name: 'Ask Company Brain' })).toBeTruthy()
  expect((screen.getByRole('button', { name: 'Ask' }) as HTMLButtonElement).disabled).toBe(true)

  await act(async () => submit('  ' + question + '  '))
  expect(screen.getByRole('status').textContent).toBe('Waiting for a worker…')
  await act(() => vi.advanceTimersByTimeAsync(1000))
  expect(screen.getByRole('status').textContent).toBe('Preparing an answer…')
  await act(() => vi.advanceTimersByTimeAsync(1000))

  const answer = within(screen.getByRole('region', { name: 'Answer' }))
  expect(answer.getByRole('status').textContent).toBe('Confirm stock with the duty technician before promising a unit.')
  expect(answer.getByRole('link', { name: /GUIDE-101/ }).getAttribute('href'))
    .toBe('/guides/GUIDE-101?version=2.0#eligibility-and-stock')
  expect(answer.getByRole('link', { name: /AGR-002-2026B/ }).getAttribute('href'))
    .toBe(window.location.origin + '/api/v1/agreements/AGR-002-2026B/pdf#page=2')
  expect(answer.getByRole('link', { name: 'HD-218' }).getAttribute('href')).toBe('/tickets/HD-218')
  expect(answer.getByText('LOAN-301 · 2026-11-20T15:45:00+02:00')).toBeTruthy()

  const [[requestUrl, request], ...polls] = fetchMock.mock.calls
  expect(new URL(String(requestUrl)).pathname).toBe('/api/v1/ask')
  expect(request?.method).toBe('POST')
  expect(request?.headers).toMatchObject({ 'Content-Type': 'application/json' })
  expect(request?.body).toBe(JSON.stringify({ question }))
  expect(polls).toHaveLength(3)
  for (const [url, options] of polls) {
    expect(new URL(String(url)).pathname).toBe('/api/v1/ask/' + jobId)
    expect(options).toMatchObject({ method: 'GET', headers: { Authorization: 'Bearer sample-token' } })
  }
})

test('Retry resubmits the failed question, then shows the insufficient-evidence outcome', async () => {
  fetchMock.mockResolvedValueOnce(Response.json({ detail: 'Ask is disabled' }, { status: 503 }))
    .mockResolvedValueOnce(Response.json(job, { status: 202 }))
    .mockResolvedValueOnce(Response.json({ job_id: jobId, status: 'insufficient_evidence' }))

  renderAt()
  submit()
  expect((await screen.findByRole('alert')).textContent).toContain('Ask is disabled on this server.')
  fireEvent.change(screen.getByRole('textbox'), { target: { value: 'A new draft' } })
  fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
  expect(await screen.findByText('There is not enough evidence to answer this question.')).toBeTruthy()
  expect((screen.getByRole('textbox') as HTMLTextAreaElement).value).toBe(question)
  expect(fetchMock.mock.calls[1][1]?.body).toBe(JSON.stringify({ question }))
})

test('a late response from a replaced question cannot poll or overwrite the new answer', async () => {
  let completeOld: (response: Response) => void = () => {}
  fetchMock.mockImplementationOnce(() => new Promise((resolve) => { completeOld = resolve }))
    .mockResolvedValueOnce(Response.json(job, { status: 202 }))
    .mockResolvedValueOnce(Response.json({ job_id: jobId, status: 'insufficient_evidence' }))

  renderAt()
  submit()
  submit('New question')
  expect(await screen.findByText('There is not enough evidence to answer this question.')).toBeTruthy()
  await act(async () => completeOld(Response.json(job, { status: 202 })))
  expect(fetchMock.mock.calls[0][1]?.signal?.aborted).toBe(true)
  expect(fetchMock).toHaveBeenCalledTimes(3)
  expect(screen.getByText('There is not enough evidence to answer this question.')).toBeTruthy()
})

test('leaving Ask while queued cancels the next poll', async () => {
  vi.useFakeTimers()
  fetchMock.mockResolvedValueOnce(Response.json(job, { status: 202 }))
    .mockResolvedValueOnce(Response.json({ job_id: jobId, status: 'queued' }))
  renderAt()
  await act(async () => submit())
  expect(screen.getByRole('status').textContent).toBe('Waiting for a worker…')

  fireEvent.click(screen.getByRole('link', { name: 'Devices' }))
  await act(() => vi.advanceTimersByTimeAsync(1000))
  expect(screen.getByRole('heading', { name: 'Devices' })).toBeTruthy()
  expect(fetchMock).toHaveBeenCalledTimes(2)
  expect(fetchMock.mock.calls[1][1]?.signal?.aborted).toBe(true)
})

test('an answered status without sources is a failed response', async () => {
  fetchMock.mockResolvedValueOnce(Response.json(job, { status: 202 }))
    .mockResolvedValueOnce(Response.json({ job_id: jobId, status: 'answered', answer: 'Uncited answer', sources: [] }))
  renderAt()
  submit()
  expect((await screen.findByRole('alert')).textContent).toContain('The Ask API returned an invalid response.')
  expect(screen.queryByText('Uncited answer')).toBeNull()
})

test('a ticket citation resolves into the existing device ticket history', async () => {
  const ticket = {
    ticket_id: 'HD-218',
    customer_id: 'CUST-002',
    device_id: 'LT-1042',
    title: 'Laptop will not start',
    status: 'resolved',
    opened_at: '2026-11-13T12:05:00Z',
    description: 'No startup screen.',
    resolution: 'Tested with an approved charger.',
  }
  fetchMock.mockImplementation(async (input) => {
    switch (new URL(String(input)).pathname) {
      case '/api/v1/tickets/HD-218': return Response.json(ticket)
      case '/api/v1/devices/LT-1042': return Response.json({
        device_id: 'LT-1042',
        status: 'in_repair',
        customer: { customer_id: 'CUST-002', organisation_name: 'West Quay Accounting' },
      })
      case '/api/v1/devices/LT-1042/tickets': return Response.json({ items: [ticket], total: 1, limit: 100, offset: 0 })
      default: throw new Error('Unexpected request')
    }
  })
  renderAt('/tickets/HD-218')
  const detail = await screen.findByRole('article', { name: 'Laptop will not start' })
  expect(within(detail).getByText(ticket.resolution)).toBeTruthy()
})
