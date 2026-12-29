import { useEffect, useState } from 'react'
import { request } from '../api/client.js'
import { dateAfterDays, toDisplayDate } from '../lib/pantry.js'
import { notifyPurchaseChanged, usePurchaseChanged } from '../lib/purchaseEvents.js'

function PortionRow({groupId,row,onRefresh}) {
  const [count,setCount] = useState(row.remaining ?? '')
  const [date,setDate] = useState(row.best_before || '')
  const [amount,setAmount] = useState(1)
  const [pending,setPending] = useState(false)
  const [error,setError] = useState('')
  const usable = row.best_before && row.best_before >= dateAfterDays()
  const available = Number.isInteger(+amount) && +amount>0 && +amount<=row.remaining
  async function save(action) {
    if (pending) return
    setPending(true)
    setError('')
    try {
      const body = {action,version:row.version,amount:action === 'count' ? +count : +amount}
      if (action === 'count' && date) body.best_before = date
      await request('/groups/'+groupId+'/meals/'+row.id+'/portions',{method:'POST',body})
      notifyPurchaseChanged()
    } catch(e) { setError(e.message) }
    finally { setPending(false) }
  }
  return <article>
    <strong>{row.name}</strong>
    <small>Приготовлено {toDisplayDate(row.cooked_at.slice(0,10))} · по плану: {row.planned}</small>
    {row.remaining != null && <>
      <p>Осталось: {row.remaining} · {row.best_before ? 'до '+toDisplayDate(row.best_before) : 'срок не указан'}</p>
      {!usable && <small>Срок неизвестен или прошёл. Проверьте блюдо перед употреблением.</small>}
      <label>Сколько порций убрать
        <input type="number" min="1" max={row.remaining} value={amount} onChange={e=>setAmount(e.target.value)} /></label>
      <button type="button" disabled={pending || !available || !usable} onClick={()=>save('eat')}>Съели</button>
      <button type="button" disabled={pending || !available} onClick={()=>save('discard')}>Выбросили</button>
    </>}
    <details open={row.remaining == null}>
      <summary>{row.remaining == null ? 'Сколько порций осталось?' : 'Сверить количество и срок'}</summary>
      <label>Остаток после еды (0, если всё съели)
        <input type="number" min="0" max="1000" value={count} onChange={e=>setCount(e.target.value)} /></label>
      <label>Срок хранения готового блюда, если известен
        <input type="date" value={date} onChange={e=>setDate(e.target.value)} /></label>
      <button type="button" disabled={pending || count === '' || !Number.isInteger(+count) || +count<0 || +count>1000}
        onClick={()=>save('count')}>Записать остаток</button>
    </details>
    {error && <p role="alert">{error} <button type="button" onClick={onRefresh}>Обновить</button></p>}
  </article>
}

export function Leftovers({groupId}) {
  const [open,setOpen] = useState(false)
  const [revision,refresh] = useState(0)
  const [rows,setRows] = useState(null)
  const [error,setError] = useState('')
  const reload = () => refresh(n=>n+1)
  usePurchaseChanged(reload)
  useEffect(() => {
    if (!open) return
    let live = true
    setError('')
    setRows(null)
    request('/groups/'+groupId+'/meals/leftovers')
      .then(data => { if(live) setRows(data) })
      .catch(e => { if(live) setError(e.message) })
    return () => { live = false }
  },[groupId,open,revision])
  return <details onToggle={e=>setOpen(e.currentTarget.open)}>
    <summary>Готовые блюда и порции</summary>
    <p>После готовки укажите фактический остаток. Ингредиенты повторно не списываются.</p>
    {error ? <p role="alert">{error} <button type="button" onClick={reload}>Повторить</button></p> :
      !rows ? <p role="status">Загрузка…</p> : !rows.length ? <p>Нет блюд с оставшимися порциями.</p> :
      rows.map(row=><PortionRow key={row.id+':'+row.version} row={row} groupId={groupId} onRefresh={reload}/>)}
  </details>
}
