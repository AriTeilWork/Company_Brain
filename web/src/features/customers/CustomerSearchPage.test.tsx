import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest'
import { AppRoutes } from '../../App.tsx'

const westQuay = {
  customer_id: 'CUST-002',
  organisation_name: 'West Quay Accounting',
  support_email: 'it@westquay.example',
  site: 'Central Office',
}

function customer(index: number) {
  return { customer_id: `CUST-${String(index).padStart(3, '0')}`, organisation_name: `Customer ${index}`, support_email: 'it@example.com', site: 'Office' }
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function page(items: unknown[], total = items.length, offset = 0, limit = 20) {
  return json({ items, total, limit, offset })
}

let fetchMock: ReturnType<typeof vi.fn<typeof fetch>>

function requests(): URL[] {
  return fetchMock.mock.calls.map(([input]) => new URL(String(input)))
}

function renderAt(path = '/customers') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppRoutes />
    </MemoryRouter>,
  )
}

function search(text: string) {
  fireEvent.change(screen.getByLabelText('Search customers'), { target: { value: text } })
  fireEvent.click(screen.getByRole('button', { name: 'Search' }))
}

beforeEach(() => {
  fetchMock = vi.fn<typeof fetch>()
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('customer search', () => {
  test('starts with a prompt and sends no request', () => {
    renderAt()

    expect(screen.getByText('Search by customer ID or organisation name.')).toBeTruthy()
    expect(fetchMock).not.toHaveBeenCalled()
  })

  test.each(['CUST-002', 'West Quay'])('searching %s finds West Quay Accounting', async (text) => {
    fetchMock.mockResolvedValue(page([westQuay]))
    renderAt()

    search(text)

    expect(await screen.findByText('West Quay Accounting')).toBeTruthy()
    expect(screen.getByText('CUST-002')).toBeTruthy()
    const url = requests()[0]
    expect(url.pathname).toBe('/api/v1/customers')
    expect(url.searchParams.get('q')).toBe(text)
    expect(url.searchParams.get('limit')).toBe('20')
    expect(url.searchParams.get('offset')).toBe('0')
  })

  test('search terms are URL-encoded', async () => {
    fetchMock.mockResolvedValue(page([]))
    renderAt()

    search('A&B #1 /?=x')

    await screen.findByText('No matching customers found.')
    const url = requests()[0]
    expect(url.search).toBe('?q=A%26B+%231+%2F%3F%3Dx&limit=20&offset=0')
    expect(url.searchParams.get('q')).toBe('A&B #1 /?=x')
  })

  test('selecting a result opens the customer detail route', async () => {
    fetchMock.mockResolvedValue(page([westQuay]))
    renderAt()
    search('West Quay')

    fireEvent.click(await screen.findByRole('link', { name: /West Quay Accounting/ }))

    expect(screen.getByRole('heading', { level: 2, name: 'Customer details' })).toBeTruthy()
    expect(requests().some((url) => url.pathname === '/api/v1/customers/CUST-002')).toBe(true)
  })

  test('pagination follows the API and keeps the search', async () => {
    fetchMock.mockImplementation((input) => {
      const offset = Number(new URL(String(input)).searchParams.get('offset'))
      return Promise.resolve(page(Array.from({ length: offset === 40 ? 5 : 20 }, (_, i) => customer(offset + i + 1)), 45, offset))
    })
    renderAt()
    search('Customer')

    expect(await screen.findByText('1–20 of 45')).toBeTruthy()
    expect((screen.getByRole('button', { name: 'Previous' }) as HTMLButtonElement).disabled).toBe(true)

    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    expect(await screen.findByText('21–40 of 45')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    expect(await screen.findByText('41–45 of 45')).toBeTruthy()
    expect((screen.getByRole('button', { name: 'Next' }) as HTMLButtonElement).disabled).toBe(true)

    expect(requests().map((url) => [url.searchParams.get('q'), url.searchParams.get('offset')])).toEqual([
      ['Customer', '0'],
      ['Customer', '20'],
      ['Customer', '40'],
    ])
  })

  test('an older response cannot replace newer results', async () => {
    let releaseOld: (response: Response) => void = () => {}
    fetchMock.mockImplementation((input, init) => {
      if (new URL(String(input)).searchParams.get('q') === 'old') {
        return new Promise<Response>((resolve, reject) => {
          releaseOld = resolve
          init?.signal?.addEventListener('abort', () => reject(init.signal?.reason))
        })
      }
      return Promise.resolve(page([westQuay]))
    })
    renderAt()

    search('old')
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
    search('West Quay')
    expect(await screen.findByText('West Quay Accounting')).toBeTruthy()
    releaseOld(page([customer(1)]))
    await new Promise((resolve) => setTimeout(resolve, 20))

    expect(screen.queryByText('Customer 1')).toBeNull()
    expect(screen.getByText('West Quay Accounting')).toBeTruthy()
    expect(fetchMock.mock.calls[0][1]?.signal?.aborted).toBe(true)
  })

  test('an empty result shows the empty state', async () => {
    fetchMock.mockResolvedValue(page([]))
    renderAt()

    search('nobody')

    expect(await screen.findByText('No matching customers found.')).toBeTruthy()
  })

  test('a failure shows an error and Retry loads the search again', async () => {
    fetchMock.mockResolvedValueOnce(json({ detail: 'boom' }, 500)).mockResolvedValueOnce(page([westQuay]))
    renderAt()
    search('West Quay')

    expect(await screen.findByText('The customer service encountered an error. Try again later.')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))

    expect(await screen.findByText('West Quay Accounting')).toBeTruthy()
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })

  test('a search in the URL runs on load, so refresh keeps it', async () => {
    fetchMock.mockResolvedValue(page([westQuay], 25, 20))
    renderAt('/customers?q=West&offset=20')

    expect(await screen.findByText('21–21 of 25')).toBeTruthy()
    expect((screen.getByLabelText('Search customers') as HTMLInputElement).value).toBe('West')
    expect(requests()[0].searchParams.get('offset')).toBe('20')
  })

  test('an offset past the last page offers a way back to the results', async () => {
    fetchMock
      .mockResolvedValueOnce(page([], 25, 100))
      .mockResolvedValueOnce(page([customer(21), customer(22), customer(23), customer(24), customer(25)], 25, 20))
    renderAt('/customers?q=Customer&offset=100')

    expect(await screen.findByText(/past the end of the results\. 25 customers match/)).toBeTruthy()
    expect(screen.queryByText('No matching customers found.')).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: 'Go to last page' }))

    expect(await screen.findByText('Customer 25')).toBeTruthy()
    expect(screen.getByText('21–25 of 25')).toBeTruthy()
    expect(requests()[1].searchParams.get('offset')).toBe('20')
  })
})
