import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { adminFeedbackApi } from '../api/client.js'
import { supportApi, supportTime } from '../lib/supportQueue.js'
import { ReplyHistory, TicketEditor, TicketSummary } from './SupportTicket.jsx'
import { FormAlert } from './FormAlert.jsx'
import { TextField } from './TextField.jsx'
import { ArrowLeftIcon } from './icons.jsx'
import '../styles/dialog.css'
import '../styles/supportQueue.css'

function Attachment({ feedbackId, itemId, index, pending, onDownload }) {
  const [url, setUrl] = useState(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let cancelled = false
    let preview
    adminFeedbackApi.fetchItem(feedbackId, itemId).then(blob => {
      if (cancelled) return
      preview = URL.createObjectURL(blob)
      setUrl(preview)
    }).catch(() => {
      if (!cancelled) setFailed(true)
    })
    return () => {
      cancelled = true
      if (preview) URL.revokeObjectURL(preview)
    }
  }, [feedbackId, itemId])

  return (
    <li>
      <button className="admin-feedback__photo-btn" type="button" onClick={() => onDownload(itemId)}
        disabled={pending} aria-label={`Скачать изображение № ${index + 1} в полном размере`}>
        {url && !failed && <img className="admin-feedback__photo" src={url} alt="" onError={() => setFailed(true)} />}
        {failed && <span>Предпросмотр недоступен</span>}
        <span>Скачать № {index + 1}</span>
      </button>
    </li>
  )
}

function ReplyForm({ pending, onSend, onCancel }) {
  const [header, setHeader] = useState('')
  const [body, setBody] = useState('')
  const [error, setError] = useState('')
  return (
    <form className="form admin-feedback__reply-form" onSubmit={event => {
      event.preventDefault()
      if (!header.trim()) return setError('Введите заголовок ответа')
      if (!pending) onSend({ header: header.trim(), body: body.trim() })
    }}>
      <TextField label="Заголовок ответа" value={header} disabled={pending} maxLength={1024} error={error}
        onChange={value => { setHeader(value); setError('') }} />
      <label className="field">
        <span className="field__label">Ответ</span>
        <textarea className="field__input field__textarea" value={body} disabled={pending}
          onChange={event => setBody(event.target.value)} rows={6} maxLength={20000} />
        <span className="field__hint">Ответ придёт пользователю в личные новости. Статус обращения не изменится.</span>
      </label>
      <button className="btn btn--primary" type="submit" disabled={pending}>
        {pending ? 'Отправляем…' : 'Отправить ответ'}
      </button>
      <button className="btn btn--ghost" type="button" onClick={onCancel} disabled={pending}>Отмена</button>
    </form>
  )
}

export function AdminFeedbackDialog({ feedbackId, onClose }) {
  const dialog = useRef(null)
  const heading = useRef(null)
  const [mode, setMode] = useState('view')
  const [detail, setDetail] = useState(null)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  const [conflict, setConflict] = useState(false)
  const [refresh, setRefresh] = useState(0)

  useLayoutEffect(() => {
    const element = dialog.current
    element.showModal()
    return () => element.close()
  }, [])

  useLayoutEffect(() => {
    dialog.current.scrollTop = 0
    heading.current.focus({ preventScroll: true })
  }, [mode, error])

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    supportApi.get(feedbackId, signal).then(data => {
      if (!signal.aborted) setDetail(data)
    }).catch(err => {
      if (!signal.aborted) setError(err.message)
    })
    return () => controller.abort()
  }, [feedbackId, refresh])

  function show(nextMode) {
    setError('')
    setNotice('')
    setMode(nextMode)
  }

  function reload() {
    setDetail(null)
    setError('')
    setConflict(false)
    setRefresh(n => n + 1)
    setMode('view')
  }

  function back() {
    if (pending) return
    if (mode === 'view') onClose()
    else if (conflict) reload()
    else show('view')
  }

  async function perform(operation) {
    if (pending) return
    setPending(true)
    setError('')
    setNotice('')
    try {
      await operation()
    } catch (err) {
      setError(err.message)
      if (mode === 'edit' && err.status === 409) setConflict(true)
    } finally {
      setPending(false)
    }
  }

  function save(payload) {
    perform(async () => {
      const updated = await supportApi.update(feedbackId, payload)
      setDetail(current => ({ ...current, ...updated }))
      setMode('view')
      setNotice('Изменения сохранены.')
    })
  }

  function send(payload) {
    perform(async () => {
      await adminFeedbackApi.reply(feedbackId, payload)
      setNotice('Ответ отправлен. Статус обращения не изменён.')
      reload()
    })
  }

  const title = { view: 'Обращение', edit: 'Изменить обращение', reply: 'Ответ на обращение' }[mode]
  return (
    <dialog className="dialog__sheet support-dialog" ref={dialog} aria-labelledby="support-title"
      onCancel={event => { event.preventDefault(); back() }}>
      <div className="news__head">
        <button type="button" className="icon-btn" onClick={back} disabled={pending}
          aria-label={mode === 'view' ? 'Назад к списку' : 'Назад к обращению'}>
          <ArrowLeftIcon />
        </button>
        <h2 className="dialog__title" id="support-title" ref={heading} tabIndex={-1}>
          {title} № {feedbackId}
        </h2>
      </div>
      {notice && <p role="status" className="support-unread">{notice}</p>}
      <FormAlert>{error}</FormAlert>
      {!detail && !error && <p role="status">Загружаем обращение…</p>}
      {(conflict || (!detail && error)) && (
        <button type="button" className="btn btn--ghost" onClick={reload}>Обновить карточку</button>
      )}
      {detail && !conflict && (
        <div className="admin-feedback__detail">
          <div className="support-line">
            <strong>{detail.login}</strong>
            <time dateTime={detail.datetime_created}>{supportTime(detail.datetime_created)}</time>
          </div>
          {mode === 'edit' && <TicketEditor detail={detail} pending={pending} onSave={save} onCancel={back} />}
          {mode === 'reply' && <ReplyForm pending={pending} onSend={send} onCancel={back} />}
          {mode === 'view' && (
            <>
              <TicketSummary item={detail} />
              <div className="support-actions">
                <button type="button" className="btn btn--primary" disabled={pending}
                  onClick={() => show('reply')}>Ответить</button>
                <button type="button" className="btn btn--ghost" disabled={pending}
                  onClick={() => show('edit')}>Изменить</button>
              </div>
            </>
          )}
          <p className="admin-feedback__text">{detail.feedback_text}</p>
          {detail.items.length > 0 && (
            <ul className="admin-feedback__photos">
              {detail.items.map((item, index) => (
                <Attachment key={item.id} feedbackId={feedbackId} itemId={item.id} index={index}
                  pending={pending} onDownload={id => perform(() => adminFeedbackApi.downloadItem(feedbackId, id))} />
              ))}
            </ul>
          )}
          <ReplyHistory replies={detail.replies} />
        </div>
      )}
    </dialog>
  )
}
