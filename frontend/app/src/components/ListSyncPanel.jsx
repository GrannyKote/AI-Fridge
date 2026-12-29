import { actions, conflictText } from '../lib/listSync.js'

function time(value) {
  return new Date(value).toLocaleString('ru-RU', {
    day:'numeric', month:'short', hour:'2-digit', minute:'2-digit',
  })
}

export function ListSyncPanel({ sync }) {
  const { data, notice, pending, sending, offline, issue, warning } = sync
  return <>
    <div className="shop__status-row">
      <small>{offline ? 'Копия без связи' : 'Обновлено'} · {time(data.savedAt)}</small>
      <button className="btn btn--ghost" type="button" disabled={sending}
        onClick={() => sync.load()}>Обновить</button>
    </div>
    {offline && <small role="status">Показан сохранённый список. Ручные правки останутся на устройстве до синхронизации.</small>}
    {warning && <small role="alert">{warning}</small>}
    {notice && <div role="status" className="shop__status-row">
      <span>{notice}</span>
      <button type="button" className="btn btn--ghost" onClick={sync.clearNotice}>Скрыть</button>
    </div>}
    {!!pending.length && <section className="meals" aria-label="Очередь правок">
      <strong>На устройстве: {pending.length}</strong>
      <small>Правки ещё не подтверждены. Сверьте их со списком ниже.</small>
      {issue && <p role="alert">{issue}</p>}
      {issue && pending[0].target && <small>{conflictText(pending[0], data)} Уберите устаревшую правку и при необходимости измените актуальную строку.</small>}
      {pending.map(entry => <div className="shop__status-row" key={entry.body.operation_id}>
        <span>{actions[entry.body.action]}: {entry.label}</span>
        <button type="button" className="btn btn--ghost" disabled={sending}
          onClick={() => sync.discard(entry)}>Убрать из очереди</button>
      </div>)}
      <button type="button" className="btn btn--primary" disabled={sending || offline}
        onClick={sync.sync}>{sending ? 'Отправляем…' : 'Синхронизировать'}</button>
    </section>}
  </>
}

export function ChangeLog({ events }) {
  if (!events.length) return null
  return <details className="shop__history">
    <summary>Последние правки семьи</summary>
    {events.map(e => <p className="shop__meta" key={e.id}>
      {time(e.at)} · {e.author || 'Участник'} · {actions[e.action]} · №{e.purchase_id}
    </p>)}
  </details>
}
