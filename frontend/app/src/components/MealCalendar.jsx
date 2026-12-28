import { useEffect, useState } from 'react'
import { mealsApi } from '../api/client.js'
import { mealNeeds } from '../lib/mealNeeds.js'
import '../styles/meals.css'

function Needs({ rows }) {
  const { needs, incomplete } = mealNeeds(rows)
  const show = (n, u) => n == null ? 'уточните количество' :
    n.toLocaleString('ru-RU', {maximumFractionDigits:6}) + ' ' + u
  if (!needs.length && !incomplete.length) return null
  return <article>
    <strong>На все блюда за период</strong>
    {!!incomplete.length && <p>Не указан состав: {incomplete.join(', ')}</p>}
    {needs.map(g => <div key={g.id}>
      <p>{g.name}: {show(g.total,g.unit)}</p>
      {g.incompatible && <small>Разные единицы: уточните пересчёт</small>}
      {g.parts.map((p,n) => <small key={n}>{p.meal} · {p.date.split('-').reverse().join('.')} · {show(p.amount,g.unit)}</small>)}
    </div>)}
  </article>
}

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
  const [recipes, setRecipes] = useState([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [revision, refresh] = useState(0)
  const [open, setOpen] = useState(false)
  useEffect(() => {
    if (!open || !start || !end || start > end) return
    let active = true
    Promise.all([mealsApi.list(groupId, start, end), mealsApi.recipes(groupId)]).then(([data, saved]) => {
      if (active) { setRows(data); setRecipes(saved) }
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
          base_portions: Number(row.base_portions || row.portions),
          ingredients: (row.ingredients || []).map(i => ({
            ...i, amount: i.amount === '' || i.amount == null ? null : Number(i.amount),
          })),
          save_recipe: !!row.save_recipe,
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

  function ingredient(index, patch) {
    setDraft({...draft, ingredients:draft.ingredients.map((i, n) => n === index ? {...i, ...patch} : i)})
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
      {!draft.id && recipes.length > 0 && <label>Из моих рецептов
        <select value="" onChange={e => {
          const r = recipes.find(x => x.meal_id === Number(e.target.value))
          if (r) setDraft({...r, planned_at:draft.planned_at})
        }}>
          <option value="">Выберите рецепт</option>
          {recipes.map(r => <option key={r.meal_id} value={r.meal_id}>{r.name} · №{r.meal_id}</option>)}
        </select>
      </label>}
      <label>Блюдо<input required maxLength={120} value={draft.name}
        onChange={e => setDraft({...draft, name:e.target.value})} /></label>
      <label>Когда готовить<input required type="datetime-local" value={draft.planned_at}
        onChange={e => setDraft({...draft, planned_at:e.target.value})} /></label>
      <label>Порции<input required type="number" min="1" max="1000" value={draft.portions}
        onChange={e => setDraft({...draft, portions:e.target.value})} /></label>
      {draft.ingredients?.length > 0 && <label>Состав указан на порций:
        <input type="number" min="1" max="1000" required value={draft.base_portions ?? draft.portions}
          onChange={e => setDraft({...draft, base_portions:e.target.value})} />
      </label>}
      {draft.ingredients?.map((i, n) => <article key={n}>
        <input aria-label="Ингредиент" placeholder="Например, рис" required maxLength={120}
          value={i.name} onChange={e => ingredient(n,{name:e.target.value})} />
        <div className="meals-range">
          <input aria-label="Количество" type="number" min="0.000001" max="1000000000" step="any"
            placeholder="Неизвестно" value={i.amount ?? ''} onChange={e => ingredient(n,{amount:e.target.value})} />
          <select aria-label="Единица" value={i.unit} onChange={e => ingredient(n,{unit:e.target.value})}>
            {['г','кг','мл','л','шт'].map(u => <option key={u}>{u}</option>)}
          </select>
        </div>
        <button type="button" onClick={() => setDraft({...draft, save_recipe:false,
          ingredients:draft.ingredients.filter((_, idx) => idx !== n)})}>Убрать</button>
      </article>)}
      <div><button type="button" onClick={() => setDraft({...draft,
        base_portions:draft.base_portions || draft.portions,
        ingredients:[...(draft.ingredients || []), {name:'', amount:'', unit:'г'}]})}>Добавить ингредиент</button></div>
      {!!draft.ingredients?.length && !recipes.some(r => r.meal_id === draft.id) &&
        <label><input type="checkbox" checked={!!draft.save_recipe}
          onChange={e => setDraft({...draft, save_recipe:e.target.checked})} />Сохранить как новый рецепт</label>}
      <button disabled={busy || !draft.name.trim()}>Сохранить</button>
      <button disabled={busy} type="button" onClick={() => setDraft(null)}>Назад</button>
    </form> : <>
      <button disabled={busy || !start || !end || start > end}
        onClick={() => setDraft({name:'', planned_at:start+'T18:00', portions:2})}>Добавить блюдо</button>
      {rows?.length === 0 && <p>На эти дни блюд пока нет</p>}
      {rows && <Needs rows={rows} />}
      {rows?.map(row => <article key={row.id}>
        <strong>{row.name}{row.cancelled && ' · Отменено'}</strong>
        <p>{describe(row)}</p>
        {row.ingredients?.map((i,n) => <small key={n}>{i.name}: {row.amounts[n] == null
          ? 'уточните количество' : row.amounts[n].toLocaleString('ru-RU', {maximumFractionDigits:6}) + ' ' + i.unit}</small>)}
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
