export function PageState({ title, detail, loading = false, onRetry, children }) {
  return (
    <div className="pantry__message">
      <div role={onRetry ? 'alert' : 'status'}>
        {loading && <span className="state-loading" aria-hidden="true" />}
        <strong>{title}</strong>
        {detail && <p>{detail}</p>}
      </div>
      {onRetry && <button className="btn btn--ghost" type="button" onClick={onRetry}>Повторить</button>}
      {children}
    </div>
  )
}
