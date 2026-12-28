import { useState } from 'react'
import { mealsApi } from '../api/client.js'

export function RecipeSchedule({groupId, recipes, start, end, onSaved}) {
  const [dates, setDates] = useState([start])
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  async function save(event) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    if (new Set(dates).size !== dates.length) {
      setMessage('Даты повторяются. Выберите разные дни.')
      return
    }
    setBusy(true)
    setMessage('')
    try {
      const rows = await mealsApi.schedule(groupId, data.get('recipe'), {
        dates, at:data.get('at'), portions:Number(data.get('portions')),
      })
      setMessage('Добавлено в план: ' + rows.length)
      setDates([start])
      onSaved()
    } catch (e) { setMessage(e.message) }
    finally { setBusy(false) }
  }
  return <details>
    <summary>Рецепт на несколько дней</summary>
    <form onSubmit={save}>
      <label>Рецепт<select required name="recipe">
        {recipes.map(r => <option value={r.meal_id} key={r.meal_id}>{r.name} · №{r.meal_id}</option>)}
      </select></label>
      <div className="meals-range">
        <label>Время<input type="time" name="at" required defaultValue="18:00" /></label>
        <label>Порций в день<input name="portions" type="number" min="1" max="1000" required defaultValue="2" /></label>
      </div>
      {dates.map((d, i) => <div key={i} className="meals-range">
        <input type="date" aria-label={'День ' + (i+1)} min={start} max={end} required value={d}
          onChange={e => setDates(dates.map((v,j) => j === i ? e.target.value : v))} />
        {dates.length > 1 && <button type="button" onClick={() => setDates(dates.filter((_,j) => i !== j))}>Убрать день</button>}
      </div>)}
      <button disabled={busy || dates.length >= 31 || start === end} type="button"
        onClick={() => setDates([...dates,''])}>Ещё день</button>
      <button disabled={busy}>Внести в план</button>
      <p role="status">{message}</p>
    </form>
  </details>
}
