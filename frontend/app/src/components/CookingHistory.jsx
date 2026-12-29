import { useEffect, useState } from 'react'
import { mealsApi } from '../api/client.js'
import { cookingHistory } from '../lib/cookingHistory.js'

export function CookingHistory({groupId, start, end, revision}) {
  const [open, setOpen] = useState(false)
  const [attempt, retry] = useState(0)
  return <details open={open} onToggle={e => setOpen(e.currentTarget.open)}>
    <summary>История приготовления</summary>
    {open && <HistoryRows key={[groupId,start,end,revision,attempt].join(':')}
      groupId={groupId} start={start} end={end} onRetry={() => retry(n => n + 1)} />}
  </details>
}

function HistoryRows({groupId, start, end, onRetry}) {
  const [records, setRecords] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => {
    let live = true
    mealsApi.history(groupId,start,end)
      .then(rows => { if (live) setRecords(cookingHistory(rows)) })
      .catch(e => { if (live) setError(e.message) })
    return () => { live = false }
  }, [groupId, start, end])
  if (error) return <p role="alert">{error} <button type="button" onClick={onRetry}>Повторить</button></p>
  if (!records) return <p role="status">Загружаем историю…</p>
  return <>
    <small>По времени списания продуктов (МСК), без отменённых операций.</small>
    {!records.length && <p>За выбранные даты приготовлений нет.</p>}
    {records.map(row => <article key={row.id}>
      <strong>{row.name}</strong>
      <p><time dateTime={row.cookedAt}>{row.when}</time> · порций: {row.portions}</p>
      {row.used.map((item,i) => <small key={i}>
        {item.name}: {item.amount.toLocaleString('ru-RU',{maximumFractionDigits:6})} {item.unit}
      </small>)}
    </article>)}
  </>
}
