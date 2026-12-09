import { useEffect, useState, type FormEvent } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { errorMessage, isAbortError, searchCustomers, useLatestRequest } from '../../api/index.ts'
import type { CustomerSummary, ListResponse } from '../../api/index.ts'

type Outcome =
  | { status: 'error'; message: string }
  | { status: 'loaded'; page: ListResponse<CustomerSummary> }

function readOffset(value: string | null): number {
  const offset = Number(value)
  return Number.isSafeInteger(offset) && offset > 0 ? offset : 0
}

/**
 * Customer search (#104). The submitted search and page live in the URL
 * (`/customers?q=West+Quay&offset=20`), so refresh and the browser's back
 * button keep them. Every new search or page aborts the previous request, and
 * a result is only shown for the request it belongs to, so an older response
 * can never replace newer results.
 */
export function CustomerSearchPage() {
  const [params, setParams] = useSearchParams()
  const location = useLocation()
  const submittedQuery = params.get('q')
  const offset = readOffset(params.get('offset'))
  const [attempt, setAttempt] = useState(0)
  const [outcome, setOutcome] = useState<{ key: string; value: Outcome } | null>(null)
  const nextSignal = useLatestRequest()

  // Identifies the request the screen currently wants.
  const requestKey = submittedQuery === null ? null : JSON.stringify([submittedQuery, offset, attempt])

  useEffect(() => {
    const signal = nextSignal()
    if (submittedQuery === null || requestKey === null) return
    searchCustomers({ q: submittedQuery, offset }, signal)
      .then((page) => {
        if (!signal.aborted) setOutcome({ key: requestKey, value: { status: 'loaded', page } })
      })
      .catch((error: unknown) => {
        if (isAbortError(error) || signal.aborted) return
        setOutcome({ key: requestKey, value: { status: 'error', message: errorMessage(error, 'customer') } })
      })
  }, [submittedQuery, offset, requestKey, nextSignal])

  const current = outcome !== null && outcome.key === requestKey ? outcome.value : null
  const loading = requestKey !== null && current === null

  function search(query: string) {
    setParams({ q: query.trim() })
    // Searching the same text again reloads it.
    setAttempt((value) => value + 1)
  }

  function goToOffset(next: number) {
    const updated = new URLSearchParams(params)
    if (next > 0) updated.set('offset', String(next))
    else updated.delete('offset')
    setParams(updated)
  }

  const page = current?.status === 'loaded' ? current.page : null
  const first = page && page.total > 0 ? page.offset + 1 : 0
  const last = page ? Math.min(page.offset + page.items.length, page.total) : 0

  return (
    <div className="page">
      <header className="page-header">
        <p className="eyebrow">Support workspace</p>
        <h1>Customers</h1>
      </header>

      {/* Re-created when the URL search changes (e.g. back button), so the input follows it. */}
      <SearchForm key={submittedQuery ?? ''} initialQuery={submittedQuery ?? ''} onSearch={search} />

      <section className="results-card" aria-labelledby="customer-results-title" aria-busy={loading}>
        <div className="section-heading">
          <span className="section-marker" aria-hidden="true" />
          <h2 id="customer-results-title">Results</h2>
        </div>

        {requestKey === null && <p className="state-message">Search by customer ID or organisation name.</p>}
        {loading && (
          <p className="state-message" role="status">
            Searching customers…
          </p>
        )}
        {current?.status === 'error' && (
          <div className="state-message state-error" role="alert">
            <p>{current.message}</p>
            <button className="secondary-button" type="button" onClick={() => setAttempt((value) => value + 1)}>
              Retry
            </button>
          </div>
        )}
        {page && page.items.length === 0 && page.total === 0 && (
          <p className="state-message">No matching customers found.</p>
        )}
        {/* An old bookmark or history entry can point past the last page. */}
        {page && page.items.length === 0 && page.total > 0 && (
          <div className="state-message">
            <p>
              This page is past the end of the results. {page.total} {page.total === 1 ? 'customer matches' : 'customers match'}.
            </p>
            <button
              className="secondary-button"
              type="button"
              onClick={() => goToOffset(Math.floor((page.total - 1) / page.limit) * page.limit)}
            >
              Go to last page
            </button>
          </div>
        )}

        {page && page.items.length > 0 && (
          <>
            <ul className="result-list">
              {page.items.map((customer) => (
                <li key={customer.customer_id}>
                  <Link
                    className="result-link"
                    to={`/customers/${encodeURIComponent(customer.customer_id)}`}
                    state={{ search: location.search }}
                  >
                    <strong>{customer.organisation_name}</strong>
                    <span>{customer.customer_id}</span>
                  </Link>
                </li>
              ))}
            </ul>
            <nav className="pagination" aria-label="Customer results pages">
              <button
                className="secondary-button"
                type="button"
                disabled={page.offset === 0}
                onClick={() => goToOffset(Math.max(0, page.offset - page.limit))}
              >
                Previous
              </button>
              <span>
                {first}–{last} of {page.total}
              </span>
              <button
                className="secondary-button"
                type="button"
                disabled={page.offset + page.limit >= page.total}
                onClick={() => goToOffset(page.offset + page.limit)}
              >
                Next
              </button>
            </nav>
          </>
        )}
      </section>
    </div>
  )
}

function SearchForm({ initialQuery, onSearch }: { initialQuery: string; onSearch: (query: string) => void }) {
  const [draft, setDraft] = useState(initialQuery)

  function submit(event: FormEvent) {
    event.preventDefault()
    onSearch(draft)
  }

  return (
    <form className="search-form" role="search" onSubmit={submit}>
      <label className="visually-hidden" htmlFor="customer-search">
        Search customers
      </label>
      <input
        id="customer-search"
        className="search-input"
        type="search"
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        placeholder="Customer ID or organisation name"
        autoComplete="off"
      />
      <button className="primary-button" type="submit">
        Search
      </button>
    </form>
  )
}
