import { useEffect, useState } from 'react'
import { pantryApi } from '../api/client.js'
import { notifyPurchaseChanged } from '../lib/purchaseEvents.js'
import '../styles/meals.css'

const labels = {
  unknown:'Неизвестный расход',
  manual:'Добавлено вручную', purchase:'Покупка', meal:'Приготовление',
  consumption:'Расход', waste:'Списание', correction:'Сверка остатка',
}

function label(row) {
  return row.kind === 'manual' && row.lines[0]?.receipt ? 'Чек · позиций: ' + row.lines.length : labels[row.kind]
}

export function StockHistory({ groupId, products }) {
  const [open, setOpen] = useState(false)
  const [rows, setRows] = useState([])
  const [before, setBefore] = useState(null)
  const [more, setMore] = useState(false)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [pending, setPending] = useState(null)
  const [failed, setFailed] = useState(null)
  async function undo(row) {
    const warning = row.kind === 'purchase' ? ' Закупка останется в истории, список не откроется заново.' : ''
    if (!window.confirm('Отменить операцию «' + label(row) + '» для ' +
      row.lines.map(l => l.name + ' ' + l.amount + ' ' + l.unit).join(', ') + '?' + warning)) return
    setPending(row.id)
    setFailed(null)
    try {
      const updated = await pantryApi.undo(groupId, row.id)
      setRows(prev => prev.map(a => a.id === updated.id ? updated : a))
      notifyPurchaseChanged()
    } catch (e) { setFailed({id:row.id, message:e.message}) }
    finally { setPending(null) }
  }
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
      <strong>{label(row)}{row.cycle_id && ' №' + row.cycle_id}</strong>
      <small>{new Date(row.created_at).toLocaleString('ru-RU')}</small>
      {row.lines.map(line => <p key={line.lot}>{line.name}: {line.previous != null && line.previous + ' → '}
        {line.amount == null ? 'нужно сверить' : line.amount + ' ' + line.unit}
        {line.receipt && line.price != null && ' · ' + line.price + ' ₽'}
        {line.replaced && ' · вместо «' + line.replaced + '»'}
        {line.unplanned && ' · вне плана'}
        {line.conflict && ' · конфликт остатков'}
        {line.actor && ' · ' + line.actor}</p>)}
      {row.undone_at && <small>Отменено: {new Date(row.undone_at).toLocaleString('ru-RU')}</small>}
      {!row.undone_at && row.lines.some(line=>line.food_log) && <small>Из журнала питания. Отмена всей записи доступна автору в день записи на экране «Сегодня».</small>}
      {!row.undone_at && !row.lines.some(line=>line.food_log) && ['purchase','manual','consumption','meal','waste'].includes(row.kind) &&
        <button disabled={pending !== null} onClick={() => undo(row)}>
          {pending === row.id ? 'Отмена…' : 'Отменить операцию'}
        </button>}
      {failed?.id === row.id && <p role="alert">{failed.message}</p>}
    </article>)}
    {more && <button disabled={loading} onClick={() => setBefore(rows.at(-1).id)}>Показать ещё</button>}
  </details>
}
