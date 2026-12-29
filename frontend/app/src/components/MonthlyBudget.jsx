import { useEffect, useState } from 'react'
import { request } from '../api/client.js'
import { budgetProgress, formatLimit, parseLimit } from '../lib/budget.js'
import '../styles/monthly-budget.css'

export function MonthlyBudget({ groupId, month, spent, incomplete }) {
  const path = '/groups/' + groupId + '/budget/' + month
  return <BudgetEditor key={path} path={path} spent={spent} incomplete={incomplete} />
}

function BudgetEditor({ path, spent, incomplete }) {
  const [data, setData] = useState(null)
  const [attempt, setAttempt] = useState(0)
  const [value, setValue] = useState('')
  const [editing, setEditing] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [conflict, setConflict] = useState(false)
  const [notice, setNotice] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    request(path, { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) setData(result) })
      .catch(e => { if (!controller.signal.aborted) setError(e.message) })
    return () => controller.abort()
  }, [path, attempt])
  const limit = data?.amount_kopecks
  const progress = budgetProgress(limit, spent, incomplete)

  async function save(amount) {
    if (busy || conflict) return
    setBusy(true)
    setError('')
    try {
      const result = await request(path, {
        method: 'PUT', body: { version: data.version, amount_kopecks: amount },
      })
      setData(result)
      setNotice(amount == null ? 'Лимит снят' : 'Бюджет сохранён')
      setEditing(false)
    } catch (e) {
      setError(e.message)
      setConflict(e.status === 409)
    } finally {
      setBusy(false)
    }
  }

  return <section className="month-limit" aria-label="Бюджет семьи">
    <div className="month-limit__head">
      <h2>Бюджет на месяц</h2>
      {data?.can_edit && !editing && !conflict && <button type="button" onClick={() => {
        setEditing(true)
        setNotice('')
        setValue(limit == null ? '' : String(limit / 100).replace('.', ','))
      }}>{limit == null ? 'Задать лимит' : 'Изменить'}</button>}
    </div>
    {data && !conflict && <>
      {limit == null ? <p>Лимит не задан</p> : <>
        <strong>{formatLimit(limit)}</strong>
        {progress ? <>
          <progress max="1" value={progress.fraction} aria-label="Доля бюджета по известным ценам"
            className={progress.over ? 'month-limit__over' : ''} />
          <p>{progress.label}</p>
        </> : <p>{incomplete ? 'Нет цен для расчёта остатка.' : 'За месяц ещё нет записей о расходах.'}</p>}
      </>}
      {!data.can_edit && <p>Изменить лимит может владелец семьи.</p>}
      {editing && <form onSubmit={e => {
        e.preventDefault()
        const amount = parseLimit(value)
        if (amount == null) setError('Введите сумму от 0,01 до 999 999 999,99 ₽ без пробелов.')
        else save(amount)
      }}>
        <label>Лимит, ₽<input required inputMode="decimal" value={value} disabled={busy}
          placeholder="Например, 25000" onChange={e => setValue(e.target.value)} /></label>
        <div className="month-limit__actions">
          <button type="submit" disabled={busy}>{busy ? 'Сохранение…' : 'Сохранить'}</button>
          <button type="button" disabled={busy} onClick={() => { setEditing(false); setError('') }}>Отмена</button>
          {limit != null && <button type="button" disabled={busy} onClick={() => save(null)}>Снять лимит</button>}
        </div>
      </form>}
    </>}
    <div role="status">{data ? notice : !error && 'Загружаем бюджет…'}</div>
    {error && <p role="alert">{error}</p>}
    {(conflict || (!data && error)) && <button type="button" onClick={() => {
      setEditing(false); setConflict(false); setError(''); setData(null); setAttempt(n => n + 1)
    }}>Обновить бюджет</button>}
  </section>
}
