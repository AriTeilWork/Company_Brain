import { useEffect, useState } from 'react'
import { Link, useLocation, useParams, useSearchParams } from 'react-router-dom'
import { api, errorMessage, isAbortError, isApiError, pathSegment, useLatestRequest } from '../../api/index.ts'
import type { GuideDetail } from '../../api/index.ts'
import { GuideMarkdown } from './GuideMarkdown.tsx'
import { guideHeadingId } from './guideHeadings.ts'

type DetailOutcome =
  | { guide: GuideDetail; status: 'loaded' }
  | { message: string; status: 'error' }
  | { status: 'not-found' }

export function GuideDetailPage() {
  const { guideId = '' } = useParams()
  const [params] = useSearchParams()
  const version = params.get('version') || undefined
  const { hash } = useLocation()
  const requestKey = JSON.stringify([guideId, version])
  const [outcome, setOutcome] = useState<{ key: string; value: DetailOutcome } | null>(null)
  const nextSignal = useLatestRequest()
  const current = outcome?.key === requestKey ? outcome.value : null
  const loading = current === null

  useEffect(() => {
    if (current?.status !== 'loaded' || !hash) return
    let anchor: string
    try {
      anchor = decodeURIComponent(hash.slice(1))
    } catch {
      return
    }
    document.getElementById(guideHeadingId(anchor))?.scrollIntoView?.()
  }, [current, hash])

  useEffect(() => {
    const signal = nextSignal()
    let active = true

    api.getJson<GuideDetail>(`guides/${pathSegment(guideId)}`, { signal, query: { version } })
      .then((guide) => {
        if (!active || signal.aborted) return
        if (guide.guide_id !== guideId || (version !== undefined && guide.version !== version)) {
          setOutcome({
            key: requestKey,
            value: { status: 'error', message: 'The guide service returned a different guide or revision.' },
          })
          return
        }
        setOutcome({ key: requestKey, value: { status: 'loaded', guide } })
      })
      .catch((error: unknown) => {
        if (!active || isAbortError(error) || signal.aborted) return
        if (isApiError(error, 'not-found')) {
          setOutcome({ key: requestKey, value: { status: 'not-found' } })
          return
        }
        setOutcome({ key: requestKey, value: { status: 'error', message: errorMessage(error, 'guide') } })
      })

    return () => {
      active = false
    }
  }, [guideId, version, requestKey, nextSignal])

  return (
    <div className="page">
      <header className="page-header">
        <p className="eyebrow">Support workspace</p>
        <h1>Support guides</h1>
      </header>

      <section className="results-card guide-detail" aria-label="Guide details" aria-busy={loading}>
        <Link className="back-link" to="/guides">
          Back to guide search
        </Link>
        {loading && (
          <p className="state-message" role="status">
            Loading support guide…
          </p>
        )}
        {current?.status === 'not-found' && (
          <p className="state-message state-error" role="alert">
            {version
              ? 'The cited guide revision is unavailable.'
              : 'This guide is no longer available as a current published guide.'}
          </p>
        )}
        {current?.status === 'error' && (
          <p className="state-message state-error" role="alert">
            {current.message}
          </p>
        )}
        {current?.status === 'loaded' && (
          <>
            <div className="section-heading">
              <span className="section-marker" aria-hidden="true" />
              <h2 id="guide-detail-title">{current.guide.title}</h2>
            </div>
            <p className="guide-metadata">
              {current.guide.guide_id} · Version {current.guide.version} · Effective from {current.guide.effective_from}
            </p>
            <GuideMarkdown content={current.guide.markdown_body} />
          </>
        )}
      </section>
    </div>
  )
}
