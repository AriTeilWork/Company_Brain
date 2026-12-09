import { isApiError } from './errors.ts'

export function errorMessage(error: unknown, subject: string): string {
  if (!isApiError(error)) return `Something went wrong while loading ${subject}. Try again.`

  switch (error.kind) {
    case 'network':
      return `Cannot reach the ${subject} service. Check the connection and try again.`
    case 'timeout':
      return `The ${subject} request timed out. Try again.`
    case 'server':
      return `The ${subject} service encountered an error. Try again later.`
    case 'validation':
      return `The ${subject} request was not accepted. Check the search text and try again.`
    case 'invalid-response':
      return `The ${subject} service returned an invalid response.`
    default:
      return `The ${subject} service returned an unexpected response (HTTP ${error.status ?? '?'}).`
  }
}
