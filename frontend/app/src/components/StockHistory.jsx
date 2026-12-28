import { useEffect, useState } from 'react'
import { pantryApi } from '../api/client.js'
import '../styles/meals.css'

const labels = {
  manual:'Добавлено вручную', purchase:'Покупка', meal:'Приготовление',
  consumption:'Расход', waste:'Списание', correction:'Сверка остатка',
}

export function StockHistory({ groupId, products }) {
  const [open, setOpen] = useState(false)
  const [rows, setRows] = useState([])
  const [before, setBefore] = useState(null)
  const [more, setMore] = useState(false)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  useEffect(() => { setBefore(null) }, [products])
  useEffect(() => {
    if (!open) return
    let active = true
    setLoading(true)
    setError('')
    pantryApi.history(groupId, before).then(data => {
      if (!active) return
      setRows(prev => before ? [...prev.filter(r => r.id >= before), ...data] : data)
      setMore(data.length === 50)
    }).catch(e => { if (active) setError(e.message) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [groupId, open, before, products])
  return <details className="meals" onToggle={e => {setOpen(e.currentTarget.open); setBefore(null)}}>
    <summary>История кладовой</summary>
    {error && <p role="alert">{error}</p>}
    {loading && <p>Загрузка…</p>}
    {!loading && !rows.length && !error && <p>Новых операций пока нет</p>}
    {rows.map(row => <article key={row.id}>
      <strong>{labels[row.kind]}{row.cycle_id && ' №' + row.cycle_id}</strong>
      <small>{new Date(row.created_at).toLocaleString('ru-RU')}</small>
      {row.lines.map(line => <p key={line.lot}>{line.name}: {line.previous != null && line.previous + ' → '}
        {line.amount} {line.unit}</p>)}
      {row.undone_at && <small>Отменено: {new Date(row.undone_at).toLocaleString('ru-RU')}</small>}
    </article>)}
    {more && <button disabled={loading} onClick={() => setBefore(rows.at(-1).id)}>Показать ещё</button>}
  </details>
}
