import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest'
import { AppRoutes } from '../../App.tsx'

const loanGuide = {
  guide_id: 'GUIDE-101',
  title: 'Loan device policy',
  version: '2.0',
  effective_from: '2026-11-16',
  effective_until: null,
}

function guide(index: number) {
  return {
    guide_id: `GUIDE-${String(index).padStart(3, '0')}`,
    title: `Guide ${index}`,
    version: '1.0',
    effective_from: '2026-01-01',
    effective_until: null,
  }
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

function renderAt(path = '/guides') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppRoutes />
    </MemoryRouter>,
  )
}

function search(text: string) {
  fireEvent.change(screen.getByLabelText('Search support guides'), { target: { value: text } })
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

describe('support guide search', () => {
  test('starts with a prompt and sends no request', () => {
    renderAt()

    expect(screen.getByText('Search by keyword to find a current support guide.')).toBeTruthy()
    expect(fetchMock).not.toHaveBeenCalled()
  })

  test('searching for loan returns current guide identity and effective date', async () => {
    fetchMock.mockResolvedValue(page([loanGuide]))
    renderAt()

    search('loan')

    expect(await screen.findByText('Loan device policy')).toBeTruthy()
    expect(screen.getByText('GUIDE-101 · Version 2.0')).toBeTruthy()
    expect(screen.getByText('Effective 2026-11-16 onward')).toBeTruthy()
    const url = requests()[0]
    expect(url.pathname).toBe('/api/v1/guides')
    expect(url.searchParams.get('q')).toBe('loan')
    expect(url.searchParams.get('limit')).toBe('20')
    expect(url.searchParams.get('offset')).toBe('0')
  })

  test('an exact laptop ID in guide search links to the device lookup', async () => {
    fetchMock.mockResolvedValueOnce(page([]))
    renderAt('/guides?q=lt-1042')

    expect(await screen.findByText('No matching support guides found.')).toBeTruthy()
    const link = screen.getByRole('link', { name: 'Look up device LT-1042' })
    expect(link.getAttribute('href')).toBe('/devices/LT-1042')
    expect(requests()[0].searchParams.get('q')).toBe('lt-1042')
  })

  test('a cited guide loads the exact version and assigns its heading anchor', async () => {
    fetchMock.mockResolvedValue(json({
      ...loanGuide, version: '1.0', markdown_body: '## Eligibility and *stock*\n\nCheck current stock. [Jump to stock](#eligibility-and-stock).',
    }))
    renderAt('/guides/GUIDE-101?version=1.0#eligibility-and-stock')

    const heading = await screen.findByRole('heading', { name: 'Eligibility and stock' })
    expect(heading.id).toBe('guide-section-eligibility-and-stock')
    expect(screen.getByRole('link', { name: 'Jump to stock' }).getAttribute('href'))
      .toBe('/guides/GUIDE-101?version=1.0#eligibility-and-stock')
    expect(requests()[0].searchParams.get('version')).toBe('1.0')
  })

  test('search terms are URL-encoded', async () => {
    fetchMock.mockResolvedValue(page([]))
    renderAt()

    search('loan & policy/#1')

    expect(await screen.findByText('No matching support guides found.')).toBeTruthy()
    expect(requests()[0].search).toBe('?q=loan+%26+policy%2F%231&limit=20&offset=0')
    expect(requests()[0].searchParams.get('q')).toBe('loan & policy/#1')
  })

  test('opening a result requests and displays that guide by ID', async () => {
    fetchMock.mockImplementation((input) => {
      const url = new URL(String(input))
      return Promise.resolve(url.pathname.endsWith('/GUIDE-101')
        ? json({ ...loanGuide, markdown_body: '# Loan device policy' })
        : page([loanGuide]))
    })
    renderAt()
    search('loan')

    fireEvent.click(await screen.findByRole('link', { name: /Loan device policy/ }))

    expect(await screen.findByRole('heading', { level: 2, name: 'Loan device policy' })).toBeTruthy()
    expect(screen.getByText('GUIDE-101 · Version 2.0 · Effective from 2026-11-16')).toBeTruthy()
    expect(requests().map((url) => url.pathname)).toEqual(['/api/v1/guides', '/api/v1/guides/GUIDE-101'])
  })

  test('renders Markdown and navigates internal guide links safely', async () => {
    const markdown = [
      '## Pickup and return',
      '',
      'Read the [next guide](/api/v1/guides/GUIDE-102#handover).',
      '',
      '- Confirm the agreement',
      '- Record the return date',
      '',
      '[External site](https://example.org/help)',
      '[Unsafe script](javascript:alert%281%29)',
      '[Unsafe data](data:text/html,hello)',
      '',
      '<img src="x" onerror="alert(1)">',
      '<script>alert(1)</script>',
    ].join('\n')
    fetchMock.mockImplementation((input) => {
      const path = new URL(String(input)).pathname
      if (path === '/api/v1/guides/GUIDE-101') {
        return Promise.resolve(json({ ...loanGuide, markdown_body: markdown }))
      }
      if (path === '/api/v1/guides/GUIDE-102') {
        return Promise.resolve(json({ ...guide(102), title: 'Handover guide', markdown_body: '# Handover guide' }))
      }
      throw new Error(`Unexpected request ${path}`)
    })
    const { container } = renderAt('/guides/GUIDE-101')

    expect(await screen.findByRole('heading', { level: 2, name: 'Pickup and return' })).toBeTruthy()
    expect(screen.getByRole('list').textContent).toContain('Record the return date')

    const internalLink = screen.getByRole('link', { name: 'next guide' })
    expect(internalLink.getAttribute('href')).toBe('/guides/GUIDE-102#handover')
    const externalLink = screen.getByRole('link', { name: 'External site' })
    expect(externalLink.getAttribute('target')).toBe('_blank')
    expect(externalLink.getAttribute('rel')).toBe('noopener noreferrer')
    expect(screen.queryByRole('link', { name: 'Unsafe script' })).toBeNull()
    expect(screen.queryByRole('link', { name: 'Unsafe data' })).toBeNull()
    expect(container.querySelector('.guide-markdown img, .guide-markdown script')).toBeNull()

    fireEvent.click(internalLink)
    expect(await screen.findByRole('heading', { level: 2, name: 'Handover guide' })).toBeTruthy()
    expect(requests().map((url) => url.pathname)).toContain('/api/v1/guides/GUIDE-102')
  })

  test('an unknown guide shows a clear not-found state', async () => {
    fetchMock.mockResolvedValue(json({ detail: 'Guide not found' }, 404))
    renderAt('/guides/GUIDE-999')

    expect((await screen.findByRole('alert')).textContent).toContain(
      'This guide is no longer available as a current published guide.',
    )
  })

  test('a guide API failure shows an error state', async () => {
    fetchMock.mockResolvedValue(json({ detail: 'unavailable' }, 503))
    renderAt('/guides/GUIDE-101')

    expect((await screen.findByRole('alert')).textContent).toContain(
      'The guide service encountered an error. Try again later.',
    )
  })

  test('pagination follows API limit and keeps the submitted search', async () => {
    fetchMock.mockImplementation((input) => {
      const offset = Number(new URL(String(input)).searchParams.get('offset'))
      const count = offset === 40 ? 5 : 20
      return Promise.resolve(page(Array.from({ length: count }, (_, index) => guide(offset + index + 1)), 45, offset))
    })
    renderAt()
    search('support')

    expect(await screen.findByText('1–20 of 45')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    expect(await screen.findByText('21–40 of 45')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    expect(await screen.findByText('41–45 of 45')).toBeTruthy()

    expect(requests().map((url) => [url.searchParams.get('q'), url.searchParams.get('offset')])).toEqual([
      ['support', '0'],
      ['support', '20'],
      ['support', '40'],
    ])
  })

  test('an older response cannot replace newer guide results', async () => {
    let releaseOld: (response: Response) => void = () => {}
    fetchMock.mockImplementation((input, init) => {
      if (new URL(String(input)).searchParams.get('q') === 'old') {
        return new Promise<Response>((resolve, reject) => {
          releaseOld = resolve
          init?.signal?.addEventListener('abort', () => reject(init.signal?.reason))
        })
      }
      return Promise.resolve(page([loanGuide]))
    })
    renderAt()

    search('old')
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
    search('loan')
    expect(await screen.findByText('Loan device policy')).toBeTruthy()
    releaseOld(page([guide(2)]))
    await new Promise((resolve) => setTimeout(resolve, 20))

    expect(screen.queryByText('Guide 2')).toBeNull()
    expect(screen.getByText('Loan device policy')).toBeTruthy()
    expect(fetchMock.mock.calls[0][1]?.signal?.aborted).toBe(true)
  })

  test('empty results show an empty state', async () => {
    fetchMock.mockResolvedValue(page([], 0))
    renderAt()
    search('no match')

    expect(await screen.findByText('No matching support guides found.')).toBeTruthy()
  })

  test('a failure shows an error and Retry repeats the query', async () => {
    fetchMock.mockResolvedValueOnce(json({ detail: 'unavailable' }, 503)).mockResolvedValueOnce(page([loanGuide]))
    renderAt()
    search('loan')

    expect(await screen.findByText('The guide service encountered an error. Try again later.')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))

    expect(await screen.findByText('Loan device policy')).toBeTruthy()
    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(requests().map((url) => url.searchParams.get('q'))).toEqual(['loan', 'loan'])
  })

  test('a search in the URL runs on load and restores the search text', async () => {
    fetchMock.mockResolvedValue(page([loanGuide], 25, 20))
    renderAt('/guides?q=loan&offset=20')

    expect(await screen.findByText('21–21 of 25')).toBeTruthy()
    expect((screen.getByLabelText('Search support guides') as HTMLInputElement).value).toBe('loan')
    expect(requests()[0].searchParams.get('offset')).toBe('20')
  })
})
