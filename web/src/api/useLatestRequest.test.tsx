import { cleanup, renderHook } from '@testing-library/react'
import { afterEach, expect, test } from 'vitest'
import { useLatestRequest } from './useLatestRequest.ts'

afterEach(cleanup)

test('a newer request aborts the previous one', () => {
  const { result } = renderHook(() => useLatestRequest())

  const first = result.current()
  const second = result.current()

  expect(first.aborted).toBe(true)
  expect(second.aborted).toBe(false)
})

test('leaving the screen aborts the running request', () => {
  const { result, unmount } = renderHook(() => useLatestRequest())
  const signal = result.current()

  unmount()

  expect(signal.aborted).toBe(true)
})

test('the function stays the same between renders', () => {
  const { result, rerender } = renderHook(() => useLatestRequest())
  const first = result.current

  rerender()

  expect(result.current).toBe(first)
})
