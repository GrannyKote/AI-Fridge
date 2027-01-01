import { useEffect, useRef, useState } from 'react'
import { loadReceipts, validGroupId } from '../api/pilotReceipts.js'
import '../styles/pilotRecruitment.css'

const decisions = {
  shown: 'Доступно для ознакомления', accepted: 'Принято', declined: 'Не дано', withdrawn: 'Согласие отозвано',
}
const dateTime = new Intl.DateTimeFormat('ru-RU', {
  timeZone: 'Europe/Moscow', dateStyle: 'medium', timeStyle: 'medium',
})

export function ReceiptHistory({ history, documents }) {
  if (!history.length) return <p role="status">В журнале нет записей. Это не означает отказ.</p>
  return <ol className="pilot-stages">
    {history.map(({ code, decision, version, digest, at }, i) => {
      const doc = documents.find(d => d.code === code && d.version === version && d.digest === digest)
      return <li className="pilot-interval" key={i}>
        <time dateTime={at}>{dateTime.format(new Date(at))} МСК</time>
        <p><strong>{decisions[decision]}</strong> · {doc?.title || code}</p>
        <p className="pilot-note">{code} · Версия: {version} · Контрольная сумма: {digest}</p>
        {doc?.available && doc.text
          ? <details><summary>Текст редакции</summary><p className="pilot-terms">{doc.text}</p></details>
          : <p>Текст этой редакции недоступен.</p>}
      </li>
    })}
  </ol>
}

export function PilotReceipts() {
  const [id, setId] = useState('')
  const [result, setResult] = useState(null)
  const pending = useRef(null)
  useEffect(() => () => pending.current?.abort(), [])

  function change(value) {
    pending.current?.abort()
    setId(value)
    setResult(null)
  }

  function submit(event) {
    event.preventDefault()
    if (!validGroupId(id) || result?.loading) return
    pending.current?.abort()
    pending.current = new AbortController()
    setResult({ loading: true })
    loadReceipts(id, pending.current.signal, setResult)
  }

  return <section className="pilot-card pilot-recruit">
    <h2>Журнал подтверждений пилота</h2>
    <form className="pilot-recruit__check" onSubmit={submit} autoComplete="off">
      <label>ID группы для просмотра журнала
        <input className="field__input" inputMode="numeric" value={id}
          onChange={event => change(event.target.value)} />
      </label>
      <div className="pilot-recruit__header">
        <button className="btn btn--ghost" type="submit" disabled={!validGroupId(id) || result?.loading}>
          {result ? 'Обновить' : 'Открыть журнал'}
        </button>
        <button className="btn btn--link" type="button" disabled={!id} onClick={() => change('')}>Очистить</button>
      </div>
    </form>
    {id && !validGroupId(id) && <p role="alert">Введите целое число от 1 до 2147483647.</p>}
    {result?.loading && <p role="status">Загружаем журнал…</p>}
    {result?.error && <p role="alert">{result.error}</p>}
    {result?.history && <ReceiptHistory history={result.history} documents={result.documents} />}
  </section>
}
