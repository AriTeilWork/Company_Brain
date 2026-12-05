import { useCallback, useEffect, useRef } from 'react'

/**
 * Gives each new request its own AbortSignal and aborts the previous one.
 * Everything still running is aborted when the component unmounts, i.e. when
 * the user navigates away. A response from an aborted request never reaches
 * the screen, so an older search can never replace a newer one.
 *
 *   const nextSignal = useLatestRequest()
 *   const signal = nextSignal()
 *   api.getJson('customers', { signal, query: { q } })
 */
export function useLatestRequest(): () => AbortSignal {
  const current = useRef<AbortController | null>(null)

  useEffect(() => () => current.current?.abort(), [])

  return useCallback(() => {
    current.current?.abort()
    const controller = new AbortController()
    current.current = controller
    return controller.signal
  }, [])
}
