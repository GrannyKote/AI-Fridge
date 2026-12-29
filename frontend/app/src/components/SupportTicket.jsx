import { useState } from 'react'
import { useAuth } from '../auth/useAuth.js'
import { roleName } from '../auth/adminAccess.js'
import { localDeadline, priorities, statuses, supportTime, ticketPayload } from '../lib/supportQueue.js'

export function TicketSummary({ item }) {
  return (
    <span className="support-summary">
      <span className="support-line">
        <strong>{statuses[item.status]}</strong>
        <span className={item.priority === 'urgent' ? 'support-urgent' : undefined}>
          {priorities[item.priority]} приоритет
        </span>
      </span>
      <span>
        {item.assignee_id == null ? 'Без ответственного' : 'Сотрудник № ' + item.assignee_id}
        {!item.answered && item.status !== 'resolved' && ' · Без ответа'}
      </span>
      <span className={item.overdue ? 'support-urgent' : undefined}>
        {item.overdue ? 'Просрочено · ' : ''}Срок: <time dateTime={item.due_at}>{supportTime(item.due_at)}</time>
      </span>
    </span>
  )
}

export function ReplyHistory({ replies }) {
  return (
    <section className="support-history" aria-labelledby="support-replies">
      <h3 id="support-replies">История ответов · {replies.length}</h3>
      {replies.length === 0 ? <p>Пока нет ответов.</p> : (
        <ol className="news__list">
          {replies.map(reply => (
            <li key={reply.id}>
              <div className="support-line">
                <span>Сотрудник № {reply.actor_id}</span>
                <time dateTime={reply.datetime_created}>{supportTime(reply.datetime_created)}</time>
              </div>
              <strong>{reply.header}</strong>
              {reply.body && <p className="admin-feedback__text">{reply.body}</p>}
              <span>{reply.datetime_seen
                ? 'Прочитано ' + supportTime(reply.datetime_seen) : 'Пользователь ещё не прочитал'}</span>
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}

export function TicketEditor({ detail, pending, onSave, onCancel }) {
  const { user } = useAuth()
  const [status, setStatus] = useState(detail.status)
  const [priority, setPriority] = useState(detail.priority)
  const [assignee, setAssignee] = useState(String(detail.assignee_id ?? ''))
  const [deadline, setDeadline] = useState(localDeadline(detail.due_at))
  const changed = status !== detail.status || priority !== detail.priority ||
    assignee !== String(detail.assignee_id ?? '') || deadline !== localDeadline(detail.due_at)

  return (
    <form className="form" onSubmit={event => {
      event.preventDefault()
      if (!pending && changed && deadline) {
        onSave(ticketPayload(detail, { status, priority, assignee, deadline }))
      }
    }}>
      <label className="field">
        <span className="field__label">Статус</span>
        <select className="field__input field__select" disabled={pending}
          value={status} onChange={event => setStatus(event.target.value)}>
          {Object.entries(statuses).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
        </select>
      </label>
      <label className="field">
        <span className="field__label">Приоритет</span>
        <select className="field__input field__select" disabled={pending}
          value={priority} onChange={event => setPriority(event.target.value)}>
          {Object.entries(priorities).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
        </select>
      </label>
      <div>
        <label className="field">
          <span className="field__label">Ответственный</span>
          <select className="field__input field__select" disabled={pending}
            value={assignee} onChange={event => setAssignee(event.target.value)}>
            <option value="">Не назначен</option>
            {detail.staff.map(staff => (
              <option key={staff.id} value={staff.id}>
                {roleName(staff.admin_role)} № {staff.id}{staff.id === user.id ? ' · Вы' : ''}
              </option>
            ))}
          </select>
        </label>
        {assignee !== String(user.id) && (
          <button type="button" className="btn btn--link" disabled={pending}
            onClick={() => setAssignee(String(user.id))}>Назначить себе</button>
        )}
      </div>
      <label className="field">
        <span className="field__label">Срок по местному времени</span>
        <input type="datetime-local" required className="field__input" disabled={pending}
          value={deadline} onChange={event => setDeadline(event.target.value)} />
        <span className="field__hint">По умолчанию срок составляет 24 часа с момента обращения.</span>
      </label>
      <div className="support-actions">
        <button type="submit" className="btn btn--primary" disabled={!changed || pending}>
          {pending ? 'Сохраняем…' : 'Сохранить'}
        </button>
        <button type="button" className="btn btn--ghost" disabled={pending} onClick={onCancel}>Отмена</button>
      </div>
    </form>
  )
}
