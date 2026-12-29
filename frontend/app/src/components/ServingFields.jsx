import { useState } from 'react'
import { familyDay, slots } from '../lib/servings.js'

export function ServingFields({ row, requiredWeight = false, planned = 1 }) {
  const [total, setTotal] = useState(row?.remaining_g ?? '')
  const [size, setSize] = useState(row?.serving_g ?? '')
  const [daily, setDaily] = useState(row?.daily || 1)
  const count = total && size ? Math.ceil(total / size) : null
  const today = familyDay()
  return <>
    <div className="meals-range">
      <label>{row ? 'Остаток, г' : 'Вес блюда, г'}
        <input name="total_g" type="number" inputMode="numeric" min="1" max="1000000" required={requiredWeight || !!size}
          placeholder="600" value={total} onChange={e => setTotal(e.target.value)} />
      </label>
      <label>Порция, г
        <input name="serving_g" type="number" inputMode="numeric" min="1" max="100000" required={requiredWeight || !!total}
          placeholder="200" value={size} onChange={e => setSize(e.target.value)} />
      </label>
    </div>
    {!requiredWeight && !total && !size && (row ?
      <label>Остаток в порциях<input name="count" type="number" min="1" max="1000" required defaultValue={row.remaining ?? planned} /></label>
      : <small>Без веса используем число порций из рецепта: {planned}.</small>)}
    <div className="meals-range">
      <label>Порций в день
        <input name="daily" type="number" inputMode="numeric" min="1" max="1000" required
          value={daily} onChange={e => setDaily(e.target.value)} />
      </label>
      <label>Приём пищи
        <select name="slot" defaultValue={row?.slot || 'Любое время'}>
          {slots.map(slot => <option key={slot}>{slot}</option>)}
        </select>
      </label>
    </div>
    {count > 0 && daily > 0 && <p role="status">Порций: {count} · по плану дней: {Math.ceil(count / daily)}
      {total % size > 0 && ' · последняя порция ' + total % size + ' г'}</p>}
    <label>Годно до включительно (обязательно)
      <input name="best_before" type="date" min={today} required defaultValue={row?.best_before || ''} />
    </label>
    <small>Укажите фактический срок с учётом условий хранения. Он не зависит от числа порций.</small>
  </>
}
