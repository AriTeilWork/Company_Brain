import { useEffect, useState } from 'react'
import { errorMessage, isAbortError, isApiError, useLatestRequest } from '../../api/index.ts'

export type Outcome<T> = { status: 'loaded'; value: T } | { status: 'not-found' } | { status: 'error'; message: string }

/**
 * Loads one resource identified by `id`, or nothing while `id` is null.
 *
 * The outcome is stored with the request it belongs to and only shown while
 * that request is still the one the screen wants: switching to another ID
 * clears the old data immediately, and a late response for an earlier ID is
 * never shown. `current` is null while loading (and while `id` is null).
 */
export function useResource<T>(
  id: string | null,
  load: (id: string, signal: AbortSignal) => Promise<T>,
  subject: string,
) {
  const [attempt, setAttempt] = useState(0)
  const [outcome, setOutcome] = useState<{ key: string; value: Outcome<T> } | null>(null)
  const nextSignal = useLatestRequest()
  const requestKey = id === null ? null : JSON.stringify([id, attempt])

  useEffect(() => {
    const signal = nextSignal()
    if (id === null || requestKey === null) return
    load(id, signal)
      .then((value) => {
        if (!signal.aborted) setOutcome({ key: requestKey, value: { status: 'loaded', value } })
      })
      .catch((error: unknown) => {
        if (isAbortError(error) || signal.aborted) return
        const value: Outcome<T> = isApiError(error, 'not-found')
          ? { status: 'not-found' }
          : { status: 'error', message: errorMessage(error, subject) }
        setOutcome({ key: requestKey, value })
      })
  }, [id, requestKey, load, subject, nextSignal])

  const current = outcome !== null && outcome.key === requestKey ? outcome.value : null
  return { current, retry: () => setAttempt((value) => value + 1) }
}
