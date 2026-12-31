import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { pantryApi, shoppingApi } from '../api/client.js'
import { addMenuPurchases, menuPurchases } from '../lib/menuPurchases.js'
import { notifyPurchaseChanged } from '../lib/purchaseEvents.js'

export function MenuPurchases({groupId, needs, reviews, today, projection}) {
  const [current,setCurrent] = useState(null)
  const [excluded,setExcluded] = useState([])
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  const [retry,setRetry] = useState(0)
  useEffect(()=>{
    let active = true
    shoppingApi.list(groupId).then(rows=>{ if (active) setCurrent(rows) })
      .catch(()=>{if (active) setError('Не удалось проверить список покупок.')})
    return ()=>{active=false}
  },[groupId,retry])
  const items = menuPurchases(needs,reviews,today,projection ?? [],current ?? [])
  const selected = items.filter(row=>!row.listed && !excluded.includes(row.id))
  const activeId = async ()=>{
    const header = await shoppingApi.status(groupId)
    return ['planned','partial'].includes(header?.status) ? header.id : undefined
  }
  async function transfer() {
    if (busy || !selected.length) return
    setBusy(true)
    try {
      const [units,id] = await Promise.all([pantryApi.units(),activeId()])
      await addMenuPurchases(selected,units,id,body=>shoppingApi.add(groupId,body),activeId)
      notifyPurchaseChanged()
    } catch (e) {
      setError(e.message + ' Часть позиций могла сохраниться. Сверьте список перед повтором.')
      setBusy(false)
    }
  }
  if (!items.length) return null
  return <section className="menu-purchases" aria-label="Ингредиенты в покупки">
    <strong>В покупки из меню</strong>
    {error ? <p role="alert">{error} <button type="button" onClick={()=>{
      setCurrent(null); setError(''); setRetry(v=>v+1)
    }}>Проверить список</button></p> : current === null || projection === null ?
      <p>Сверяем с покупками…</p> : <>
      {items.some(row=>!row.listed && row.unchecked) &&
        <small>Если остаток неизвестен, указано всё количество по рецепту. Снимите отметки с того, что есть дома, или уточните остатки ниже.</small>}
      {items.map(row=><label key={row.id}>
        <input type="checkbox" disabled={busy || row.listed} checked={!row.listed && !excluded.includes(row.id)}
          onChange={e=>setExcluded(e.target.checked ? excluded.filter(id=>id!==row.id) : [...excluded,row.id])}/>
        <span>{row.name} · {Number(row.quantity).toLocaleString('ru-RU',{maximumFractionDigits:6})} {row.unit}
          {row.listed ? ' · уже в списке, сверьте количество' : row.unchecked ? ' · по рецепту' : ' · докупить'}</span>
      </label>)}
      {items.some(row=>!row.listed) && <button type="button" disabled={busy || !selected.length} onClick={transfer}>
        {busy ? 'Добавляем…' : 'Добавить в покупки · ' + selected.length}
      </button>}
    </>}
    <Link to="/shopping">Открыть покупки</Link>
  </section>
}
