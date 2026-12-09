import { Link } from 'react-router-dom'
import { getTicket, listCustomerTickets, listDeviceTickets } from '../../api/index.ts'
import type { ListResponse, TicketDetail, TicketSummary } from '../../api/index.ts'
import { ErrorState } from '../shared/ErrorState.tsx'
import { useResource } from '../shared/useResource.ts'

/** Whose ticket history to show. */
export type TicketScope = { kind: 'customer' | 'device'; id: string }

const loaders = { customer: listCustomerTickets, device: listDeviceTickets }

type TicketHistoryProps = {
  scope: TicketScope
  /** The open ticket, identified by ID (not by its position in the list). */
  selectedTicketId: string | null
  onSelect: (ticketId: string | null) => void
}

/**
 * A customer's or device's ticket history, newest first, with the selected
 * ticket's details (#108). The selection lives in the page URL, so changing
 * customers or devices also clears it.
 */
export function TicketHistory({ scope, selectedTicketId, onSelect }: TicketHistoryProps) {
  const history = useResource<ListResponse<TicketSummary>>(scope.id, loaders[scope.kind], 'ticket')

  return (
    <section className="results-card" aria-labelledby="ticket-history-title" aria-busy={history.current === null}>
      <div className="section-heading">
        <span className="section-marker" aria-hidden="true" />
        <h2 id="ticket-history-title">Ticket history</h2>
      </div>

      {history.current === null && (
        <p className="state-message" role="status">
          Loading tickets…
        </p>
      )}
      {/* A missing customer or device is reported by the page itself. */}
      {history.current?.status === 'error' && <ErrorState message={history.current.message} onRetry={history.retry} />}
      {history.current?.status === 'loaded' && (
        <TicketList page={history.current.value} scope={scope} selectedTicketId={selectedTicketId} onSelect={onSelect} />
      )}

      {selectedTicketId !== null && (
        <SelectedTicket scope={scope} ticketId={selectedTicketId} onClose={() => onSelect(null)} />
      )}
    </section>
  )
}

function TicketList({
  page,
  scope,
  selectedTicketId,
  onSelect,
}: {
  page: ListResponse<TicketSummary>
  scope: TicketScope
  selectedTicketId: string | null
  onSelect: (ticketId: string) => void
}) {
  if (page.items.length === 0) {
    return (
      <p className="state-message">
        No tickets are recorded for this {scope.kind === 'customer' ? 'customer' : 'laptop'}.
      </p>
    )
  }

  return (
    <>
      <ul className="result-list">
        {page.items.map((ticket) => (
          <li key={ticket.ticket_id}>
            <button
              className="result-link ticket-row"
              type="button"
              aria-current={ticket.ticket_id === selectedTicketId ? 'true' : undefined}
              onClick={() => onSelect(ticket.ticket_id)}
            >
              <strong>
                {ticket.ticket_id} · {ticket.title}
              </strong>
              <span>
                {humanize(ticket.status)} · opened <OpenedAt value={ticket.opened_at} />
              </span>
            </button>
          </li>
        ))}
      </ul>
      {page.total > page.items.length && (
        <p className="state-message">
          Showing the newest {page.items.length} of {page.total} tickets.
        </p>
      )}
    </>
  )
}

function SelectedTicket({ scope, ticketId, onClose }: { scope: TicketScope; ticketId: string; onClose: () => void }) {
  const ticket = useResource<TicketDetail>(ticketId, getTicket, 'ticket')
  const current = ticket.current
  // A ticket ID from an old link may belong to someone else; don't show it under this history.
  const belongsHere =
    current?.status === 'loaded' &&
    (scope.kind === 'customer' ? current.value.customer_id : current.value.device_id) === scope.id

  return (
    <article className="ticket-detail" aria-labelledby="ticket-detail-title" aria-busy={current === null}>
      <div className="ticket-detail-header">
        <h3 id="ticket-detail-title">{belongsHere ? current.value.title : `Ticket ${ticketId}`}</h3>
        <button className="secondary-button" type="button" onClick={onClose}>
          Close ticket
        </button>
      </div>

      {current === null && (
        <p className="state-message" role="status">
          Loading ticket…
        </p>
      )}
      {(current?.status === 'not-found' || (current?.status === 'loaded' && !belongsHere)) && (
        <div className="state-message state-error" role="alert">
          <p>
            Ticket <code>{ticketId}</code> was not found in this {scope.kind === 'customer' ? 'customer' : 'laptop'}
            &apos;s history.
          </p>
        </div>
      )}
      {current?.status === 'error' && <ErrorState message={current.message} onRetry={ticket.retry} />}
      {belongsHere && <TicketFields ticket={current.value} />}
    </article>
  )
}

function TicketFields({ ticket }: { ticket: TicketDetail }) {
  return (
    <dl className="detail-list">
      <div>
        <dt>Ticket ID</dt>
        <dd>{ticket.ticket_id}</dd>
      </div>
      <div>
        <dt>Status</dt>
        <dd>{humanize(ticket.status)}</dd>
      </div>
      <div>
        <dt>Opened</dt>
        <dd>
          <OpenedAt value={ticket.opened_at} />
        </dd>
      </div>
      <div>
        <dt>Customer</dt>
        <dd>
          <Link to={`/customers/${encodeURIComponent(ticket.customer_id)}`}>{ticket.customer_id}</Link>
        </dd>
      </div>
      <div>
        <dt>Laptop</dt>
        <dd>
          {ticket.device_id === null ? (
            <span className="detail-note">No associated laptop</span>
          ) : (
            <Link to={`/devices/${encodeURIComponent(ticket.device_id)}`}>{ticket.device_id}</Link>
          )}
        </dd>
      </div>
      <div className="detail-wide">
        <dt>Description</dt>
        <dd className="detail-text">{ticket.description}</dd>
      </div>
      <div className="detail-wide">
        <dt>Resolution</dt>
        <dd className="detail-text">
          {ticket.resolution === null ? <span className="detail-note">Unresolved</span> : ticket.resolution}
        </dd>
      </div>
    </dl>
  )
}

const openedAtFormat = new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeStyle: 'short' })

/** The opening time in the viewer's time zone; the exact timestamp stays in `dateTime`. */
function OpenedAt({ value }: { value: string }) {
  const date = new Date(value)
  return <time dateTime={value}>{Number.isNaN(date.getTime()) ? value : openedAtFormat.format(date)}</time>
}

function humanize(value: string): string {
  return value.replaceAll('_', ' ')
}
