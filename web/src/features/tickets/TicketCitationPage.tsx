import { Navigate, useParams } from 'react-router-dom'
import { getTicket, pathSegment } from '../../api/index.ts'
import { ErrorState } from '../shared/ErrorState.tsx'
import { useResource } from '../shared/useResource.ts'

export function TicketCitationPage() {
  const { ticketId = '' } = useParams()
  const { current, retry } = useResource(ticketId, getTicket, 'ticket')
  if (current?.status === 'loaded' && current.value.ticket_id === ticketId) {
    const ticket = current.value
    const history = ticket.device_id === null
      ? `/customers/${pathSegment(ticket.customer_id)}`
      : `/devices/${pathSegment(ticket.device_id)}`
    return <Navigate to={`${history}?ticket=${pathSegment(ticketId)}`} replace />
  }

  return (
    <div className="page">
      <header className="page-header"><h1>Support ticket</h1></header>
      <section className="results-card">
        {current === null && <p className="state-message" role="status">Loading support ticket…</p>}
        {current?.status === 'error' && <ErrorState message={current.message} onRetry={retry} />}
        {(current?.status === 'not-found' || current?.status === 'loaded') && (
          <p className="state-message state-error" role="alert">This support ticket could not be found.</p>
        )}
      </section>
    </div>
  )
}
