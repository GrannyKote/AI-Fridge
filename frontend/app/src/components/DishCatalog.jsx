import { useEffect, useState } from 'react'
import { mealsApi } from '../api/client.js'
import { dishPreview, dishDraft, searchDishes } from '../lib/dishCatalog.js'

export function DishCatalog({groupId, day, onChoose, onClose}) {
  const [rows, setRows] = useState(null)
  const [error, setError] = useState('')
  const [category, setCategory] = useState('')
  const [query, setQuery] = useState('')
  const [limit, setLimit] = useState(5)
  const [portions, setPortions] = useState(2)
  const [selected, setSelected] = useState(null)

  useEffect(() => {
    let live = true
    mealsApi.catalog(groupId).then(data => { if (live) setRows(data) })
      .catch(e => { if (live) setError(e.message) })
    return () => { live = false }
  }, [groupId])

  const matches = searchDishes(rows || [],query,category)
  function reset() { setSelected(null); setLimit(5) }
  return <section className="dish-library" aria-label="Каталог блюд">
    <div className="dish-row"><strong>Каталог блюд</strong>
      <button type="button" onClick={onClose}>Закрыть</button></div>
    {error ? <p role="alert">Каталог не загрузился: {error}. Можно добавить блюдо вручную.</p>
      : !rows ? <p role="status">Загружаем блюда…</p> : <>
      <label>Название или ингредиент
        <input type="search" placeholder="Например, рис или плов" value={query}
          onChange={e => {setQuery(e.target.value); reset()}} /></label>
      <div className="dish-filters">{['',...new Set(rows.map(d => d.category))].map(c =>
        <button type="button" key={c} aria-pressed={c === category}
          onClick={() => {setCategory(c); reset()}}>{c || 'Все'}</button>)}</div>
      <div className="dish-row"><span role="status">Найдено: {matches.length}</span>
        <span>Порций: <button type="button" aria-label="Уменьшить порции" disabled={portions <= 1}
          onClick={() => setPortions(portions-1)}>−</button>
          <strong>{portions}</strong>
          <button type="button" aria-label="Увеличить порции" disabled={portions >= 1000}
            onClick={() => setPortions(portions+1)}>+</button></span></div>
      {!matches.length && <p>Измените запрос или выберите «Все». Можно ввести своё блюдо вручную.</p>}
      {matches.slice(0,limit).map(d => {
        const open = selected === d.id
        const list = dishPreview(d,portions)
        return <article key={d.id}>
          <button type="button" className="dish-title" aria-expanded={open}
            onClick={() => setSelected(open ? null : d.id)}>{d.name}
            <small>{d.category} · {open ? 'Скрыть состав' : 'Показать состав'}</small>
          </button>
          {open && <>
            {list.map(i => <div key={i.name} className="dish-row">
              <span>{i.name}</span><b>{i.amount.toLocaleString('ru-RU')} {i.unit}</b></div>)}
            {list.some(i => i.unit === 'шт' && !Number.isInteger(i.amount)) &&
              <p>Есть доля штуки. При покупке проверьте, сколько целых штук нужно.</p>}
            <p>Примерный состав без воды и приправ по вкусу. Можно изменить до сохранения.</p>
            <button type="button" className="dish-choose"
              onClick={() => onChoose(dishDraft(d,portions,day))}>Выбрать для плана</button>
          </>}
        </article>
      })}
      {matches.length > limit && <button type="button" onClick={() => setLimit(limit+5)}>Показать ещё</button>}
    </>}
  </section>
}
