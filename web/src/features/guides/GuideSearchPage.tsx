import { useEffect, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { errorMessage, isAbortError, pathSegment, searchGuides, useLatestRequest } from '../../api/index.ts'
import type { GuideSummary, ListResponse } from '../../api/index.ts'

type SearchOutcome =
  | { status: 'error'; message: string }
  | { status: 'loaded'; page: ListResponse<GuideSummary> }

function readOffset(value: string | null): number {
  const offset = Number(value)
  return Number.isSafeInteger(offset) && offset > 0 ? offset : 0
}

export function GuideSearchPage() {
  const [params, setParams] = useSearchParams()
  const submittedQuery = params.get('q')
  const offset = readOffset(params.get('offset'))
  const query = submittedQuery?.trim() ?? ''
  const deviceId = /^LT-\d+$/i.test(query) ? query.toUpperCase() : null
  const [attempt, setAttempt] = useState(0)
  const [outcome, setOutcome] = useState<{ key: string; value: SearchOutcome } | null>(null)
  const nextSignal = useLatestRequest()
  const requestKey = submittedQuery === null ? null : JSON.stringify([submittedQuery, offset, attempt])

  useEffect(() => {
    const signal = nextSignal()
    if (submittedQuery === null || requestKey === null) return

    searchGuides({ q: submittedQuery, offset }, signal)
      .then((page) => {
        if (!signal.aborted) setOutcome({ key: requestKey, value: { status: 'loaded', page } })
      })
      .catch((error: unknown) => {
        if (isAbortError(error) || signal.aborted) return
        setOutcome({ key: requestKey, value: { status: 'error', message: errorMessage(error, 'guide') } })
      })
  }, [submittedQuery, offset, requestKey, nextSignal])

  const current = outcome?.key === requestKey ? outcome.value : null
  const loading = requestKey !== null && current === null
  const page = current?.status === 'loaded' ? current.page : null
  const first = page?.items.length ? page.offset + 1 : 0
  const last = page ? Math.min(page.offset + page.items.length, page.total) : 0

  function search(query: string) {
    setParams({ q: query.trim() })
    setAttempt((value) => value + 1)
  }

  function goToOffset(next: number) {
    const updated = new URLSearchParams(params)
    if (next > 0) updated.set('offset', String(next))
    else updated.delete('offset')
    setParams(updated)
  }

  return (
    <div className="page">
      <header className="page-header">
        <p className="eyebrow">Support workspace</p>
        <h1>Support guides</h1>
      </header>

      <GuideSearchForm key={submittedQuery ?? ''} initialQuery={submittedQuery ?? ''} onSearch={search} />

      <section className="results-card" aria-labelledby="guide-results-title" aria-busy={loading}>
        <div className="section-heading">
          <span className="section-marker" aria-hidden="true" />
          <h2 id="guide-results-title">Results</h2>
        </div>

        {requestKey === null && <p className="state-message">Search by keyword to find a current support guide.</p>}
        {deviceId && (
          <p className="state-message">
            <Link to={`/devices/${pathSegment(deviceId)}`}>Look up device {deviceId}</Link>
          </p>
        )}
        {loading && (
          <p className="state-message" role="status">
            Searching support guides…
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
        {page && page.total === 0 && <p className="state-message">No matching support guides found.</p>}
        {page && page.total > 0 && page.items.length === 0 && (
          <p className="state-message">No guides on this page. Use Previous to return to a page with results.</p>
        )}

        {page && page.items.length > 0 && (
          <ul className="result-list">
            {page.items.map((guide) => (
              <li key={guide.guide_id}>
                <Link className="result-link" to={`/guides/${pathSegment(guide.guide_id)}`}>
                  <strong>{guide.title}</strong>
                  <span>{guide.guide_id} · Version {guide.version}</span>
                  <span>
                    Effective {guide.effective_from}
                    {guide.effective_until ? ` to ${guide.effective_until}` : ' onward'}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}

        {page && page.total > 0 && (
          <nav className="pagination" aria-label="Support guide result pages">
            <button
              className="secondary-button"
              type="button"
              disabled={page.offset === 0}
              onClick={() => goToOffset(Math.max(0, page.offset - page.limit))}
            >
              Previous
            </button>
            <span>{page.items.length ? `${first}–${last} of ${page.total}` : `0 of ${page.total} on this page`}</span>
            <button
              className="secondary-button"
              type="button"
              disabled={page.offset + page.limit >= page.total}
              onClick={() => goToOffset(page.offset + page.limit)}
            >
              Next
            </button>
          </nav>
        )}
      </section>
    </div>
  )
}

function GuideSearchForm({
  initialQuery,
  onSearch,
}: {
  initialQuery: string
  onSearch: (query: string) => void
}) {
  const [draft, setDraft] = useState(initialQuery)

  function submit(event: FormEvent) {
    event.preventDefault()
    onSearch(draft)
  }

  return (
    <form className="search-form" role="search" onSubmit={submit}>
      <label className="visually-hidden" htmlFor="guide-search">
        Search support guides
      </label>
      <input
        id="guide-search"
        className="search-input"
        type="search"
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        placeholder="Search support guides"
        autoComplete="off"
      />
      <button className="primary-button" type="submit">
        Search
      </button>
    </form>
  )
}
