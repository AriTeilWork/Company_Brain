/** An error message with a Retry button, used by the detail pages. */
export function ErrorState({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="state-message state-error" role="alert">
      <p>{message}</p>
      <button className="secondary-button" type="button" onClick={onRetry}>
        Retry
      </button>
    </div>
  )
}
