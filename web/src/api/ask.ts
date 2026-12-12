import { api, pathSegment } from './client.ts'
import { ApiError } from './errors.ts'

interface AskJob {
  job_id: string
  poll_token: string
}

export interface AskSource {
  passage_id: string
  kind: string
  source_id: string
  source_url: string
  version?: string | null
  heading?: string | null
  heading_anchor?: string | null
  page_number?: number | null
  source_timestamp?: string | null
}

type AskStatus =
  | { status: 'queued' | 'running' }
  | { status: 'answered'; answer: string; sources: AskSource[] }
  | { status: 'insufficient_evidence' }
  | { status: 'failed'; error_code: string }

const jobIdPattern = /^[a-f\d]{8}(?:-[a-f\d]{4}){3}-[a-f\d]{12}$/i

function nonEmptyString(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0
}

function isSource(value: unknown): value is AskSource {
  if (typeof value !== 'object' || value === null) return false
  const source = value as Partial<AskSource>
  return (
    nonEmptyString(source.passage_id) &&
    nonEmptyString(source.kind) &&
    nonEmptyString(source.source_id) &&
    nonEmptyString(source.source_url) &&
    [source.version, source.heading, source.heading_anchor, source.source_timestamp].every(
      (field) => field == null || typeof field === 'string',
    ) &&
    (source.page_number == null || (Number.isInteger(source.page_number) && source.page_number > 0))
  )
}

function invalidResponse() {
  return new ApiError('invalid-response', 'The Ask API returned an invalid response.')
}

export async function submitAsk(question: string, signal: AbortSignal): Promise<AskJob> {
  const job = await api.postJson<Partial<AskJob>>('ask', { question }, { signal })
  if (!nonEmptyString(job.job_id) || !jobIdPattern.test(job.job_id) ||
      !nonEmptyString(job.poll_token) || !/^[\x21-\x7e]+$/.test(job.poll_token)) {
    throw invalidResponse()
  }
  return { job_id: job.job_id, poll_token: job.poll_token }
}

export async function pollAsk(job: AskJob, signal: AbortSignal): Promise<AskStatus> {
  const result = await api.getJson<Partial<AskStatus> & { job_id?: string }>(
    `ask/${pathSegment(job.job_id)}`,
    { signal, bearerToken: job.poll_token },
  )
  if (result.job_id !== job.job_id) throw invalidResponse()

  switch (result.status) {
    case 'queued':
    case 'running':
    case 'insufficient_evidence':
      return { status: result.status }
    case 'answered':
      if (nonEmptyString(result.answer) && Array.isArray(result.sources) &&
          result.sources.length > 0 && result.sources.every(isSource)) {
        return { status: 'answered', answer: result.answer, sources: result.sources }
      }
      break
    case 'failed':
      if (nonEmptyString(result.error_code)) return { status: 'failed', error_code: result.error_code }
      break
  }
  throw invalidResponse()
}
