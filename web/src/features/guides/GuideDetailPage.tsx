import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, errorMessage, isAbortError, isApiError, pathSegment, useLatestRequest } from '../../api/index.ts'
import type { GuideDetail } from '../../api/index.ts'
import { GuideMarkdown } from './GuideMarkdown.tsx'

type DetailOutcome =
  | { guide: GuideDetail; status: 'loaded' }
  | { message: string; status: 'error' }
  | { status: 'not-found' }

export function GuideDetailPage() {
  const { guideId = '' } = useParams()
  const [outcome, setOutcome] = useState<{ guideId: string; value: DetailOutcome } | null>(null)
  const nextSignal = useLatestRequest()
  const current = outcome?.guideId === guideId ? outcome.value : null
  const loading = current === null

  useEffect(() => {
    const signal = nextSignal()
    let active = true

    api.getJson<GuideDetail>(`guides/${pathSegment(guideId)}`, { signal })
      .then((guide) => {
        if (!active || signal.aborted) return
        if (guide.guide_id !== guideId) {
          setOutcome({
            guideId,
            value: { status: 'error', message: 'The guide service returned a different guide.' },
          })
          return
        }
        setOutcome({ guideId, value: { status: 'loaded', guide } })
      })
      .catch((error: unknown) => {
        if (!active || isAbortError(error) || signal.aborted) return
        if (isApiError(error, 'not-found')) {
          setOutcome({ guideId, value: { status: 'not-found' } })
          return
        }
        setOutcome({ guideId, value: { status: 'error', message: errorMessage(error, 'guide') } })
      })

    return () => {
      active = false
    }
  }, [guideId, nextSignal])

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
            This guide is no longer available as a current published guide.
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
