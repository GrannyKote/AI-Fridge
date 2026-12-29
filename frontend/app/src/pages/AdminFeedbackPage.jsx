import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { AdminFeedbackDialog } from '../components/AdminFeedbackDialog.jsx'
import { AdminShell } from '../components/AdminShell.jsx'
import { TicketSummary } from '../components/SupportTicket.jsx'
import { filters, queueQuery, supportApi, supportTime } from '../lib/supportQueue.js'
import '../styles/dialog.css'
import '../styles/supportQueue.css'

export function QueueItem({ item, onOpen }) {
  return (
    <li>
      <button type="button" aria-haspopup="dialog" onClick={() => onOpen(item.id)}
        className={`admin-feedback__item${item.is_seen ? '' : ' admin-feedback__item--unread'}`}>
        <span className="support-line">
          <strong>№ {item.id}</strong>
          {!item.is_seen && <span className="support-unread">Не прочитано</span>}
          <time className="admin-feedback__time" dateTime={item.datetime_created}>
            {supportTime(item.datetime_created)}
          </time>
        </span>
        <strong>{item.login}</strong>
        <span className="admin-feedback__preview">{item.text_preview}</span>
        <TicketSummary item={item} />
      </button>
    </li>
  )
}

export default function AdminFeedbackPage() {
  const [params, setParams] = useSearchParams()
  const { filter, page } = queueQuery(params)
  const [refresh, setRefresh] = useState(0)
  const [result, setResult] = useState(null)
  const [openId, setOpenId] = useState(null)
  const key = [filter, page, refresh].join(':')
  const current = result?.key === key ? result : null

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    supportApi.list(filter, page, signal).then(data => {
      if (!signal.aborted) setResult({ key, data })
    }).catch(err => {
      if (!signal.aborted) setResult({ key, error: err.message })
    })
    return () => controller.abort()
  }, [key, filter, page])

  function navigate(nextFilter, nextPage) {
    setParams({ filter: nextFilter, page: String(nextPage) }, { replace: true })
    window.scrollTo(0, 0)
  }

  return (
    <AdminShell title="Очередь поддержки">
      <div className="support-line">
        <label className="field support-filter">
          <span className="field__label">Обращения</span>
          <select className="field__input field__select" value={filter}
            onChange={event => navigate(event.target.value, 1)}>
            {Object.entries(filters).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          </select>
        </label>
        <button type="button" className="btn btn--link" disabled={!current}
          onClick={() => setRefresh(n => n + 1)}>{current?.error ? 'Повторить' : 'Обновить'}</button>
      </div>
      {!current && <p role="status">Загружаем обращения…</p>}
      {current?.error && <p role="alert">{current.error}</p>}
      {current?.data?.items.length === 0 && <p role="status">По этому фильтру обращений нет.</p>}
      {current?.data?.items.length > 0 && (
        <ul className="news__list admin-feedback__list">
          {current.data.items.map(item => <QueueItem key={item.id} item={item} onOpen={setOpenId} />)}
        </ul>
      )}
      {(page > 1 || current?.data?.has_more) && (
        <nav className="support-line" aria-label="Страницы очереди">
          <button type="button" className="btn btn--link" disabled={page === 1}
            onClick={() => navigate(filter, page - 1)}>Назад</button>
          <span>Страница {page}</span>
          <button type="button" className="btn btn--link" disabled={!current?.data?.has_more}
            onClick={() => navigate(filter, page + 1)}>Далее</button>
        </nav>
      )}
      {openId != null && (
        <AdminFeedbackDialog feedbackId={openId} onClose={() => {
          setOpenId(null)
          setRefresh(n => n + 1)
        }} />
      )}
    </AdminShell>
  )
}
