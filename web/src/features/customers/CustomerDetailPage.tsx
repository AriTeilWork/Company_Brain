import { useEffect, useState } from 'react'
import { Link, useLocation, useParams } from 'react-router-dom'
import {
  errorMessage,
  agreementPdfHref,
  listCustomerAgreements,
  getCustomer,
  isAbortError,
  isApiError,
  listCustomerDevices,
  useLatestRequest,
} from '../../api/index.ts'
import type { CustomerAgreement, CustomerDevice, CustomerSummary, ListResponse } from '../../api/index.ts'

type Outcome<T> = { status: 'loaded'; value: T } | { status: 'not-found' } | { status: 'error'; message: string }

/**
 * Loads one resource for the current customer. The outcome is stored with the
 * request it belongs to and only shown while that request is still the one the
 * screen wants, so opening another customer immediately clears the old data
 * and a late response for the previous customer is never shown.
 */
function useCustomerResource<T>(
  customerId: string,
  load: (customerId: string, signal: AbortSignal) => Promise<T>,
  subject: string,
) {
  const [attempt, setAttempt] = useState(0)
  const [outcome, setOutcome] = useState<{ key: string; value: Outcome<T> } | null>(null)
  const nextSignal = useLatestRequest()
  const requestKey = JSON.stringify([customerId, attempt])

  useEffect(() => {
    const signal = nextSignal()
    load(customerId, signal)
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
  }, [customerId, requestKey, load, subject, nextSignal])

  const current = outcome !== null && outcome.key === requestKey ? outcome.value : null
  return { current, retry: () => setAttempt((value) => value + 1) }
}

/**
 * Customer details and registered laptops (#105). The two are loaded
 * separately, so a failure loading laptops leaves the customer details visible.
 */
export function CustomerDetailPage() {
  const { customerId = '' } = useParams()
  const customer = useCustomerResource<CustomerSummary>(customerId, getCustomer, 'customer')
  const devices = useCustomerResource<ListResponse<CustomerDevice>>(customerId, listCustomerDevices, 'laptop')
  const agreements = useCustomerResource<ListResponse<CustomerAgreement>>(
    customerId,
    listCustomerAgreements,
    'agreement',
  )
  const notFound = customer.current?.status === 'not-found'
  const backTo = `/customers${searchFromState(useLocation().state)}`

  return (
    <div className="page">
      <header className="page-header">
        <p className="eyebrow">Support workspace</p>
        <h1>Customers</h1>
      </header>

      <Link className="back-link" to={backTo}>
        Back to customer search
      </Link>

      <section className="results-card" aria-labelledby="customer-details-title" aria-busy={customer.current === null}>
        <div className="section-heading">
          <span className="section-marker" aria-hidden="true" />
          <h2 id="customer-details-title">Customer details</h2>
        </div>

        {customer.current === null && (
          <p className="state-message" role="status">
            Loading customer…
          </p>
        )}
        {notFound && (
          <div className="state-message state-error" role="alert">
            <p>
              Customer <code>{customerId}</code> was not found.
            </p>
          </div>
        )}
        {customer.current?.status === 'error' && (
          <ErrorState message={customer.current.message} onRetry={customer.retry} />
        )}
        {customer.current?.status === 'loaded' && <CustomerFields customer={customer.current.value} />}
      </section>

      {!notFound && (
        <section className="results-card" aria-labelledby="customer-laptops-title" aria-busy={devices.current === null}>
          <div className="section-heading">
            <span className="section-marker" aria-hidden="true" />
            <h2 id="customer-laptops-title">Registered laptops</h2>
          </div>

          {devices.current === null && (
            <p className="state-message" role="status">
              Loading laptops…
            </p>
          )}
          {/* The customer request reports a missing customer; nothing more to say here. */}
          {devices.current?.status === 'error' && (
            <ErrorState message={devices.current.message} onRetry={devices.retry} />
          )}
          {devices.current?.status === 'loaded' && <DeviceList page={devices.current.value} />}
        </section>
      )}

      {!notFound && (
        <section
          className="results-card"
          aria-labelledby="customer-agreements-title"
          aria-busy={agreements.current === null}
        >
          <div className="section-heading">
            <span className="section-marker" aria-hidden="true" />
            <h2 id="customer-agreements-title">Support agreements</h2>
          </div>

          {agreements.current === null && (
            <p className="state-message" role="status">
              Loading agreements…
            </p>
          )}
          {agreements.current?.status === 'error' && (
            <ErrorState message={agreements.current.message} onRetry={agreements.retry} />
          )}
          {agreements.current?.status === 'loaded' && <AgreementList page={agreements.current.value} />}
        </section>
      )}
    </div>
  )
}

/** The search the user came from, passed by the search page, so "Back" returns to the same results. */
function searchFromState(state: unknown): string {
  if (typeof state !== 'object' || state === null || !('search' in state)) return ''
  const search = state.search
  return typeof search === 'string' && search.startsWith('?') ? search : ''
}

function CustomerFields({ customer }: { customer: CustomerSummary }) {
  return (
    <dl className="detail-list">
      <div>
        <dt>Organisation</dt>
        <dd>{customer.organisation_name}</dd>
      </div>
      <div>
        <dt>Customer ID</dt>
        <dd>{customer.customer_id}</dd>
      </div>
      <div>
        <dt>Support email</dt>
        <dd>
          <a href={`mailto:${customer.support_email}`}>{customer.support_email}</a>
        </dd>
      </div>
      <div>
        <dt>Site</dt>
        <dd>{customer.site}</dd>
      </div>
    </dl>
  )
}

function DeviceList({ page }: { page: ListResponse<CustomerDevice> }) {
  if (page.items.length === 0) {
    return <p className="state-message">No laptops are registered to this customer.</p>
  }

  return (
    <>
      <ul className="result-list">
        {page.items.map((device) => (
          <li key={device.device_id}>
            <Link className="result-link" to={`/devices/${encodeURIComponent(device.device_id)}`}>
              <strong>{device.device_id}</strong>
              <span>
                {device.manufacturer} {device.model} · {device.status.replaceAll('_', ' ')}
              </span>
            </Link>
          </li>
        ))}
      </ul>
      {page.total > page.items.length && (
        <p className="state-message">
          Showing the first {page.items.length} of {page.total} laptops.
        </p>
      )}
    </>
  )
}

function AgreementList({ page }: { page: ListResponse<CustomerAgreement> }) {
  if (page.items.length === 0) {
    return <p className="state-message">No support agreements are registered to this customer.</p>
  }

  return (
    <>
      <ul className="result-list agreement-list">
        {page.items.map((agreement) => (
          <li className="agreement-item" key={agreement.agreement_id}>
            <div className="agreement-details">
              <strong>{agreement.title}</strong>
              <span>
                {agreement.agreement_id} · {agreement.support_plan}
              </span>
              <span>
                Valid {agreement.valid_from} – {agreement.valid_until} (inclusive)
              </span>
            </div>
            <a
              className="secondary-button agreement-open"
              href={agreementPdfHref(agreement.pdf_url)}
              target="_blank"
              rel="noopener noreferrer"
            >
              Open PDF
              {' '}
              <span className="visually-hidden">for {agreement.agreement_id}</span>
            </a>
          </li>
        ))}
      </ul>
      {page.total > page.items.length && (
        <p className="state-message">
          Showing the first {page.items.length} of {page.total} agreements.
        </p>
      )}
    </>
  )
}

function ErrorState({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="state-message state-error" role="alert">
      <p>{message}</p>
      <button className="secondary-button" type="button" onClick={onRetry}>
        Retry
      </button>
    </div>
  )
}
