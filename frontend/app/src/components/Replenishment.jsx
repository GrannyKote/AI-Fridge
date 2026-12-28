import { useState } from 'react'
import { mealsApi } from '../api/client.js'
import { replenishments } from '../lib/replenish.js'

export function Replenishment({groupId, reviews, today, onSaved, onAdd}) {
  const [edit,setEdit] = useState(null)
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  const [hidden,setHidden] = useState([])
  const rows = replenishments(reviews,today)
  async function save(event) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    const amount = data.get('amount') === '' ? null : Number(data.get('amount'))
    setBusy(true)
    setError('')
    try {
      const saved = await mealsApi.review(groupId, {
        name:data.get('name'), unit:data.get('unit'), amount,
        state:amount == null ? 'unknown' : 'confirmed',
        threshold:data.get('threshold') ? Number(data.get('threshold')) : null,
        best_before:amount ? data.get('date') || null : null,
      })
      onSaved(saved)
      setEdit(null)
    } catch (e) { setError(e.message) }
    finally { setBusy(false) }
  }
  return <details>
    <summary>Пополнение по порогу · {rows.length}</summary>
    <p>Отдельно от расчёта по блюдам. Сверьте со списком, чтобы не добавить товар дважды.</p>
    {rows.map(r => <article key={r.id}>
      <strong>{r.name} · порог {r.threshold} {r.unit}</strong>
      {r.missing == null ? <p>Сколько осталось? Сверьте количество и срок.</p> :
        <p>Подтверждено: {r.amount} {r.unit}. {r.missing ? 'До порога не хватает ' + r.missing + ' ' + r.unit : 'Пополнение не нужно'}</p>}
      {r.missing > 0 && !hidden.includes(r.id) && <>
        <button onClick={() => onAdd({name:r.name,unit:r.unit,quantity:String(r.missing)})}>Проверить и добавить</button>
        <button onClick={() => setHidden([...hidden,r.id])}>Не сейчас</button>
      </>}
      <button disabled={busy} onClick={() => setEdit(r)}>Сверить или изменить порог</button>
    </article>)}
    {!edit ? <button onClick={() => setEdit({})}>Задать порог</button> :
      <form key={edit.id || 'new'} onSubmit={save}>
        <label>Продукт<input name="name" required maxLength={120} defaultValue={edit.name} readOnly={!!edit.id} /></label>
        <label>Единица<select name="unit" defaultValue={edit.unit}>
          {(edit.id ? [edit.unit] : ['г','мл','шт']).map(u => <option key={u}>{u}</option>)}
        </select></label>
        <label>Порог (пусто для отключения)<input name="threshold" type="number" min="0.000001" max="1000000000"
          step="any" required={!edit.id} defaultValue={edit.threshold} /></label>
        <label>В наличии (пусто, если неизвестно)<input name="amount" type="number" min="0" step="any" /></label>
        <label>Годен до<input type="date" name="date" /></label>
        <small>Сохранится новая сверка, количество в кладовой не изменится.</small>
        <button disabled={busy}>Сохранить сверку</button>
        <button type="button" disabled={busy} onClick={() => setEdit(null)}>Назад</button>
        {error && <p role="alert">{error}</p>}
      </form>}
  </details>
}
