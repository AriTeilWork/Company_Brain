import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { agreementPdfHref, isApiError, pathSegment, useLatestRequest } from '../../api/index.ts'
import { pollAsk, submitAsk, type AskSource } from '../../api/ask.ts'
import { ErrorState } from '../shared/ErrorState.tsx'

const maxQuestionLength = 4000
const pollIntervalMs = 1000
const askTimeoutMs = 5 * 60 * 1000
const timeoutMessage = 'The question timed out. Try again.'

type AskView =
  | { kind: 'progress'; message: string }
  | { kind: 'answer'; answer: string; sources: AskSource[] }
  | { kind: 'insufficient-evidence' }
  | { kind: 'error'; message: string; question: string }

function waitForNextPoll(signal: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    signal.throwIfAborted()
    const timer = setTimeout(() => {
      signal.removeEventListener('abort', abort)
      resolve()
    }, pollIntervalMs)
    function abort() {
      clearTimeout(timer)
      reject(signal.reason)
    }
    signal.addEventListener('abort', abort, { once: true })
  })
}

function requestError(error: unknown): string {
  if (!isApiError(error)) return 'The Ask request failed. Try again.'
  if (error.status === 503) {
    return error.detail === 'Ask is disabled'
      ? 'Ask is disabled on this server.'
      : 'The Ask service is unavailable. Try again.'
  }
  if (error.status === 401) return 'The server rejected access to this question. Try again.'
  switch (error.kind) {
    case 'not-found': return 'This question is no longer available. Try again.'
    case 'validation': return 'Enter a question of 1–4,000 characters and try again.'
    case 'network': return 'Cannot reach the Ask API. Check the connection and try again.'
    case 'timeout': return 'The Ask API request timed out. Try again.'
    case 'invalid-response': return error.message
    default: return 'The Ask request failed. Try again.'
  }
}

function workerError(code: string): string {
  switch (code) {
    case 'model_unavailable': return "The worker's model is unavailable. Try again when the worker is ready."
    case 'job_timeout':
    case 'inference_timeout':
    case 'lease_expired': return timeoutMessage
    case 'invalid_model_output': return 'The worker returned an invalid answer. Try again.'
    default: return 'The worker could not answer the question. Try again.'
  }
}

function Source({ source }: { source: AskSource }) {
  const id = pathSegment(source.source_id)
  if (id === '.' || id === '..') return <>{source.source_id}</>

  if (source.kind === 'guide' && source.version) {
    const query = new URLSearchParams({ version: source.version }).toString()
    const anchor = source.heading_anchor ? `#${pathSegment(source.heading_anchor)}` : ''
    return (
      <Link to={`/guides/${id}?${query}${anchor}`} target="_blank" rel="noopener noreferrer">
        {source.source_id} · v{source.version}{source.heading ? ` · ${source.heading}` : ''}
      </Link>
    )
  }
  if (source.kind === 'agreement' && source.page_number) {
    const href = agreementPdfHref(`/api/v1/agreements/${id}/pdf#page=${source.page_number}`)
    return (
      <a href={href} target="_blank" rel="noopener noreferrer">
        {source.source_id} · page {source.page_number}
      </a>
    )
  }
  if (source.kind === 'ticket') {
    return <Link to={`/tickets/${id}`} target="_blank" rel="noopener noreferrer">{source.source_id}</Link>
  }
  return <>{source.source_id}{source.source_timestamp ? ` · ${source.source_timestamp}` : ''}</>
}

export function AskPage() {
  const [question, setQuestion] = useState('')
  const [view, setView] = useState<AskView | null>(null)
  const nextSignal = useLatestRequest()
  const trimmed = question.trim()

  async function ask(submittedQuestion: string) {
    const latest = nextSignal()
    const deadline = AbortSignal.timeout(askTimeoutMs)
    const signal = AbortSignal.any([latest, deadline])
    setView({ kind: 'progress', message: 'Submitting your question…' })
    try {
      const job = await submitAsk(submittedQuestion, signal)
      signal.throwIfAborted()
      setView({ kind: 'progress', message: 'Waiting for a worker…' })
      while (true) {
        const result = await pollAsk(job, signal)
        signal.throwIfAborted()
        switch (result.status) {
          case 'queued':
          case 'running':
            setView({
              kind: 'progress',
              message: result.status === 'queued' ? 'Waiting for a worker…' : 'Preparing an answer…',
            })
            await waitForNextPoll(signal)
            break
          case 'answered':
            setView({ kind: 'answer', answer: result.answer, sources: result.sources })
            return
          case 'insufficient_evidence':
            setView({ kind: 'insufficient-evidence' })
            return
          case 'failed':
            setView({ kind: 'error', message: workerError(result.error_code), question: submittedQuestion })
            return
        }
      }
    } catch (error) {
      if (!latest.aborted) {
        setView({
          kind: 'error',
          message: deadline.aborted ? timeoutMessage : requestError(error),
          question: submittedQuestion,
        })
      }
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    if (trimmed.length > 0 && trimmed.length <= maxQuestionLength) void ask(trimmed)
  }

  return (
    <div className="page">
      <header className="page-header">
        <h1>Ask Company Brain</h1>
      </header>
      <form className="search-form" onSubmit={submit}>
        <label className="visually-hidden" htmlFor="ask-question">Question for Company Brain</label>
        <textarea
          id="ask-question"
          className="search-input ask-input"
          placeholder="Ask a question about your devices or support…"
          rows={2}
          maxLength={maxQuestionLength}
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
        />
        <button className="primary-button" type="submit" disabled={!trimmed || trimmed.length > maxQuestionLength}>
          Ask
        </button>
      </form>

      {view?.kind === 'progress' && (
        <div className="results-card" role="status">{view.message}</div>
      )}
      {view?.kind === 'insufficient-evidence' && (
        <div className="results-card" role="status">There is not enough evidence to answer this question.</div>
      )}
      {view?.kind === 'error' && (
        <div className="results-card">
          <ErrorState message={view.message} onRetry={() => {
            setQuestion(view.question)
            void ask(view.question)
          }} />
        </div>
      )}
      {view?.kind === 'answer' && (
        <section className="results-card" aria-labelledby="ask-answer-title">
          <div className="section-heading">
            <span className="section-marker" aria-hidden="true" />
            <h2 id="ask-answer-title">Answer</h2>
          </div>
          <p className="ask-answer" role="status">{view.answer}</p>
          <h3 className="ask-sources-title">Sources</h3>
          <ul className="ask-sources">
            {view.sources.map((source) => <li key={source.passage_id}><Source source={source} /></li>)}
          </ul>
        </section>
      )}
    </div>
  )
}
