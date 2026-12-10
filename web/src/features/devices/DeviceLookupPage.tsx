import { useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { errorMessage, getDevice, isAbortError, isApiError, useLatestRequest } from '../../api/index.ts'
import type { DeviceDetail } from '../../api/index.ts'
import { TicketHistory } from '../tickets/TicketHistory.tsx'

type Outcome = { status: 'loaded'; device: DeviceDetail } | { status: 'not-found' } | { status: 'error'; message: string }

/**
 * Exact device lookup (#106). `/devices` shows the lookup form and
 * `/devices/:deviceId` also shows that device, so a lookup can be bookmarked,
 * refreshed and opened from a customer's laptop list. There is deliberately no
 * device search: the ID must match exactly.
 *
 * A result is only shown for the request it belongs to, so a newer lookup
 * immediately hides the previous device, also when the newer lookup fails.
 */
export function DeviceLookupPage() {
  const { deviceId } = useParams()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const [attempt, setAttempt] = useState(0)
  const [outcome, setOutcome] = useState<{ key: string; value: Outcome } | null>(null)
  const nextSignal = useLatestRequest()

  const requestKey = deviceId === undefined ? null : JSON.stringify([deviceId, attempt])

  useEffect(() => {
    const signal = nextSignal()
    if (deviceId === undefined || requestKey === null) return
    getDevice(deviceId, signal)
      .then((device) => {
        if (!signal.aborted) setOutcome({ key: requestKey, value: { status: 'loaded', device } })
      })
      .catch((error: unknown) => {
        if (isAbortError(error) || signal.aborted) return
        const value: Outcome = isApiError(error, 'not-found')
          ? { status: 'not-found' }
          : { status: 'error', message: errorMessage(error, 'device') }
        setOutcome({ key: requestKey, value })
      })
  }, [deviceId, requestKey, nextSignal])

  const current = outcome !== null && outcome.key === requestKey ? outcome.value : null
  const loading = requestKey !== null && current === null

  function lookUp(id: string) {
    navigate(`/devices/${encodeURIComponent(id)}`)
    // Looking up the same ID again reloads it.
    setAttempt((value) => value + 1)
  }

  return (
    <div className="page">
      <header className="page-header">
        <p className="eyebrow">Support workspace</p>
        <h1>Devices</h1>
      </header>

      {/* Re-created when the route changes (e.g. back button), so the input follows it. */}
      <LookupForm key={deviceId ?? ''} initialId={deviceId ?? ''} onLookUp={lookUp} />

      <section className="results-card" aria-labelledby="device-details-title" aria-busy={loading}>
        <div className="section-heading">
          <span className="section-marker" aria-hidden="true" />
          <h2 id="device-details-title">Device details</h2>
        </div>

        {requestKey === null && <p className="state-message">Enter an exact device ID, for example LT-1042.</p>}
        {loading && (
          <p className="state-message" role="status">
            Looking up device…
          </p>
        )}
        {current?.status === 'not-found' && (
          <div className="state-message state-error" role="alert">
            <p>
              No device with ID <code>{deviceId}</code> was found. Check the ID; it must match exactly.
            </p>
          </div>
        )}
        {current?.status === 'error' && (
          <div className="state-message state-error" role="alert">
            <p>{current.message}</p>
            <button className="secondary-button" type="button" onClick={() => setAttempt((value) => value + 1)}>
              Retry
            </button>
          </div>
        )}
        {current?.status === 'loaded' && <DeviceFields device={current.device} />}
      </section>

      {current?.status === 'loaded' && (
        <TicketHistory
          scope={{ kind: 'device', id: current.device.device_id }}
          selectedTicketId={params.get('ticket')}
          onSelect={(ticketId) => setParams(ticketId === null ? {} : { ticket: ticketId })}
        />
      )}
    </div>
  )
}

function DeviceFields({ device }: { device: DeviceDetail }) {
  return (
    <dl className="detail-list">
      <div>
        <dt>Device ID</dt>
        <dd>{device.device_id}</dd>
      </div>
      <div>
        <dt>Status</dt>
        <dd>{device.status.replaceAll('_', ' ')}</dd>
      </div>
      <div>
        <dt>Manufacturer and model</dt>
        <dd>
          {device.manufacturer} {device.model}
        </dd>
      </div>
      <div>
        <dt>Serial number</dt>
        <dd>{device.serial_number}</dd>
      </div>
      <div>
        <dt>Operating system</dt>
        <dd>{device.operating_system}</dd>
      </div>
      <div>
        <dt>Site</dt>
        <dd>{device.site}</dd>
      </div>
      <div>
        <dt>Customer</dt>
        <dd>
          <Link to={`/customers/${encodeURIComponent(device.customer.customer_id)}`}>
            {device.customer.organisation_name}
          </Link>{' '}
          <span className="detail-note">{device.customer.customer_id}</span>
        </dd>
      </div>
    </dl>
  )
}

function LookupForm({ initialId, onLookUp }: { initialId: string; onLookUp: (id: string) => void }) {
  const [draft, setDraft] = useState(initialId)

  function submit(event: FormEvent) {
    event.preventDefault()
    const id = draft.trim()
    if (id !== '') onLookUp(id)
  }

  return (
    <form className="search-form" role="search" onSubmit={submit}>
      <label className="visually-hidden" htmlFor="device-lookup">
        Device ID
      </label>
      <input
        id="device-lookup"
        className="search-input"
        type="search"
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        placeholder="Exact device ID, e.g. LT-1042"
        autoComplete="off"
        spellCheck={false}
      />
      <button className="primary-button" type="submit">
        Look up
      </button>
    </form>
  )
}
