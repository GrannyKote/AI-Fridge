import { useEffect, useState } from 'react'
import { mealsApi } from '../api/client.js'
import '../styles/meals.css'

function day(offset) {
  const d = new Date()
  d.setDate(d.getDate() + offset)
  return [d.getFullYear(), d.getMonth() + 1, d.getDate()].map(n => String(n).padStart(2, '0')).join('-')
}

function describe(row) {
  const [date, time] = row.planned_at.split('T')
  return date.split('-').reverse().join('.') + ' в ' + time.slice(0, 5) + ' · порций: ' + row.portions
}

export function MealCalendar({ groupId }) {
  const [start, setStart] = useState(() => day(0))
  const [end, setEnd] = useState(() => day(6))
  const [draft, setDraft] = useState(null)
  const [rows, setRows] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [revision, refresh] = useState(0)
  const [open, setOpen] = useState(false)
  useEffect(() => {
    if (!open || !start || !end || start > end) return
    let active = true
    mealsApi.list(groupId, start, end).then(data => {
      if (active) setRows(data)
    }).catch(e => { if (active) setError(e.message) })
    return () => { active = false }
  }, [open, groupId, start, end, revision])

  async function submit(row, cancel = false) {
    setBusy(true)
    setError('')
    try {
      if (cancel) await mealsApi.cancel(groupId, row)
      else {
        await mealsApi.save(groupId, row, {
          name: row.name.trim(), portions: Number(row.portions), planned_at: row.planned_at,
        })
        const target = row.planned_at.slice(0, 10)
        if (target < start || target > end) { setStart(target); setEnd(target) }
      }
      setDraft(null)
      setRows(null)
      refresh(v => v + 1)
    } catch (e) { setError(e.message) }
    finally { setBusy(false) }
  }

  return <details className="meals" onToggle={e => setOpen(e.currentTarget.open)}>
    <summary>План блюд</summary>
    <div className="meals-range">
      <label>С<input type="date" value={start} onChange={e => { setStart(e.target.value); setRows(null); setError('') }} /></label>
      <label>По<input type="date" value={end} onChange={e => { setEnd(e.target.value); setRows(null); setError('') }} /></label>
    </div>
    {(!start || !end || start > end) && <p>Проверьте даты периода</p>}
    {error && <p role="alert">{error} <button onClick={() => {
      setDraft(null); setError(''); refresh(v => v + 1)
    }}>Обновить</button></p>}
    {draft ? <form onSubmit={e => { e.preventDefault(); submit(draft) }}>
      <label>Блюдо<input required maxLength={120} value={draft.name}
        onChange={e => setDraft({...draft, name:e.target.value})} /></label>
      <label>Когда готовить<input required type="datetime-local" value={draft.planned_at}
        onChange={e => setDraft({...draft, planned_at:e.target.value})} /></label>
      <label>Порции<input required type="number" min="1" max="1000" value={draft.portions}
        onChange={e => setDraft({...draft, portions:e.target.value})} /></label>
      <button disabled={busy || !draft.name.trim()}>Сохранить</button>
      <button disabled={busy} type="button" onClick={() => setDraft(null)}>Назад</button>
    </form> : <>
      <button disabled={busy || !start || !end || start > end}
        onClick={() => setDraft({name:'', planned_at:start+'T18:00', portions:2})}>Добавить блюдо</button>
      {rows?.length === 0 && <p>На эти дни блюд пока нет</p>}
      {rows?.map(row => <article key={row.id}>
        <strong>{row.name}{row.cancelled && ' · Отменено'}</strong>
        <p>{describe(row)}</p>
        {row.version > 1 && <small>Исходно: {row.original.name}, {describe(row.original)}</small>}
        {!row.cancelled && <div>
          <button disabled={busy} onClick={() => setDraft(row)}>Изменить</button>
          <button disabled={busy} onClick={() => {
            if (window.confirm('Отменить блюдо «' + row.name + '»?')) submit(row, true)
          }}>Отменить блюдо</button>
        </div>}
      </article>)}
    </>}
  </details>
}
