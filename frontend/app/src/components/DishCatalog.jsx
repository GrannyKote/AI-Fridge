import { useEffect, useState } from 'react'
import { mealsApi, request } from '../api/client.js'
import { dishPreview, dishDraft, searchDishes, savedFavourites } from '../lib/dishCatalog.js'
import { dishPhoto } from '../lib/dishPhotos.js'
import { draftKey } from '../lib/formDraft.js'
import { useAuth } from '../auth/useAuth.js'
import '../styles/dishCards.css'

const rubles = new Intl.NumberFormat('ru-RU',{style:'currency',currency:'RUB'})

function PublishedPhoto({groupId, dish}) {
  const [photo, setPhoto] = useState(null)
  useEffect(() => {
    const controller = new AbortController()
    request('/groups/'+groupId+'/meals/catalog/'+dish.id+'/'+dish.version+'/photo',
      {signal:controller.signal}).then(data => {
        if (!controller.signal.aborted)
          setPhoto(data.photo?.startsWith('data:image/jpeg;base64,') ? data.photo : '')
      }).catch(() => {if (!controller.signal.aborted) setPhoto('')})
    return () => controller.abort()
  }, [groupId,dish.id,dish.version])
  return photo ? <figure><img src={photo} alt={dish.name} /></figure> :
    <small>{photo === null ? 'Загружаем фото…' : 'Фото сейчас недоступно'}</small>
}

function DishDetails({dish,portions,photo,groupId}) {
  const {cost,nutrition:n} = dish
  const p = n?.per_portion
  return <>
    {dish.has_photo && <PublishedPhoto groupId={groupId} dish={dish} />}
    {dish.yield_g && <p>Примерный выход на выбранные порции: {
      (dish.yield_g * portions / dish.base_portions).toLocaleString('ru-RU',{maximumFractionDigits:1})
    } г.</p>}
    {photo && <figure>
      <img loading="lazy" src={photo.src} alt={'Иллюстрация: '+dish.name} />
      <figcaption>Иллюстрация, подача и состав могут отличаться. <a href={photo.source}
        target="_blank" rel="noreferrer">{photo.author}</a> · <a href={photo.terms}
        target="_blank" rel="noreferrer">{photo.licence}</a> · копия в WebP</figcaption>
    </figure>}
    <h4>Как приготовить</h4>
    <ol>{dish.steps?.map((s,i) => <li key={i}>{s}</li>)}</ol>
    {cost && <div className="dish-estimate"><strong>{cost.per_portion != null ?
      'Примерно '+rubles.format(cost.per_portion*portions)+' · '+rubles.format(cost.per_portion)+' за порцию'
      : 'Стоимость пока неизвестна'}</strong>
      <small>{cost.note} {cost.missing.length ? 'Не хватает данных: '+cost.missing.join(', ')+'.' : ''}</small>
    </div>}
    {n && <>
      <h4>На порцию, ориентировочно</h4>
      {p ? <div className="dish-macros">{p.kcal} ккал · Б {p.protein} г · Ж {p.fat} г · У {p.carbs} г</div>
        : <p>Нет данных для расчёта: {n.missing.join(', ')}.</p>}
      <p>Возможные аллергены: {n.allergens.join(', ') || 'нет отметок в справочнике'}.</p>
      <small>{n.warning}</small>
      <details><summary>Как получена оценка</summary>
        <small>{n.manual ? n.attribution :
          <a href="https://fdc.nal.usda.gov/download-datasets/" target="_blank" rel="noreferrer">{n.attribution}</a>}</small>
        {n.assumptions.map(a => <p key={a}>{a}</p>)}
        <p>Для исходного состава без замен. Дополнительное масло, вода, соль и приправы могут не учитываться.</p>
      </details>
    </>}
  </>
}

export function DishCatalog({groupId, day, onChoose, onClose, sectionRef}) {
  const [rows, setRows] = useState(null)
  const [error, setError] = useState('')
  const [category, setCategory] = useState('')
  const [query, setQuery] = useState('')
  const [limit, setLimit] = useState(5)
  const [portions, setPortions] = useState(2)
  const [selected, setSelected] = useState(null)
  const [minutes,setMinutes] = useState('')
  const [difficulty,setDifficulty] = useState('')
  const [photos,setPhotos] = useState(false)
  const [savedOnly,setSavedOnly] = useState(false)
  const [avoid,setAvoid] = useState([])
  const [exclude,setExclude] = useState('')
  const {user} = useAuth()
  const key = draftKey(user,groupId,'favourites')
  const [saved,setSaved] = useState(() => savedFavourites(key))
  const [saveFailed,setSaveFailed] = useState(false)
  function toggle(id) {
    const next = saved.includes(id) ? saved.filter(n => n !== id) : saved.concat(id)
    setSaved(next)
    try {
      if (key) localStorage.setItem(key,JSON.stringify(next))
      setSaveFailed(!key)
    } catch { setSaveFailed(true) }
  }

  useEffect(() => {
    let live = true
    mealsApi.catalog(groupId).then(data => { if (live) setRows(data) })
      .catch(e => { if (live) setError(e.message) })
    return () => { live = false }
  }, [groupId])

  const matches = searchDishes(rows || [],query,category,{minutes,difficulty,avoid,exclude,
    favourites:savedOnly && saved,photos:photos && dishPhoto})
  function reset() { setSelected(null); setLimit(5) }
  return <section className="dish-library" aria-label="Каталог блюд" ref={sectionRef} tabIndex={-1}>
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
      <div className="dish-refine">
        <label>Время<select value={minutes} onChange={e => {setMinutes(e.target.value);reset()}}>
          <option value="">Любое</option>{[15,30,45,60].map(m => <option key={m} value={m}>До {m} мин</option>)}</select></label>
        <label>Сложность<select value={difficulty} onChange={e => {setDifficulty(e.target.value);reset()}}>
          <option value="">Любая</option>{[...new Set(rows.map(d => d.difficulty))].map(v =>
            <option key={v}>{v}</option>)}</select></label>
      </div>
      <details className="dish-avoid">
        <summary>Пищевые ограничения{(avoid.length || exclude.trim()) ? ' · включены' : ''}</summary>
        <small>Скрыть блюда с отмеченными аллергенами. Не все ингредиенты и следы учтены. Фильтр не гарантирует безопасность при аллергии.</small>
        <div className="dish-filters" role="group" aria-label="Исключить отмеченные аллергены">
          {[...new Set(rows.flatMap(d => d.nutrition?.allergens || []))].sort((a,b) => a.localeCompare(b,'ru')).map(tag =>
            <button type="button" key={tag} aria-pressed={avoid.includes(tag)} onClick={() => {
              setAvoid(avoid.includes(tag) ? avoid.filter(t => t !== tag) : [...avoid,tag]); reset()
            }}>{tag}</button>)}
        </div>
        <label>Скрыть по названию ингредиента
          <input value={exclude} maxLength={180} placeholder="Например, лук, морковь"
            onChange={e => {setExclude(e.target.value);reset()}} /></label>
        {(!!avoid.length || exclude.trim()) && <button type="button"
          onClick={() => {setAvoid([]);setExclude('');reset()}}>Снять ограничения</button>}
      </details>
      <div className="dish-filters">
        <button type="button" aria-pressed={savedOnly} onClick={() => {setSavedOnly(!savedOnly);reset()}}>Избранное · {saved.length}</button>
        <button type="button" aria-pressed={photos} onClick={() => {setPhotos(!photos);reset()}}>С фото</button>
      </div>
      {saveFailed && <p role="alert">Избранное доступно только до закрытия каталога.</p>}
      {savedOnly && <small>Избранное хранится в этом браузере для выбранной семьи и профиля.</small>}
      <div className="dish-row"><span role="status">Найдено: {matches.length}</span>
        <span>Порций: <button type="button" aria-label="Уменьшить порции" disabled={portions <= 1}
          onClick={() => setPortions(portions-1)}>−</button>
          <strong>{portions}</strong>
          <button type="button" aria-label="Увеличить порции" disabled={portions >= 1000}
            onClick={() => setPortions(portions+1)}>+</button></span></div>
      {!matches.length && <><p>Подходящих блюд нет. Можно ввести своё блюдо вручную.</p>
        <button type="button" onClick={() => {
          setQuery('');setCategory('');setMinutes('');setDifficulty('');setPhotos(false);setSavedOnly(false)
          setAvoid([]);setExclude('');reset()
        }}>Сбросить фильтры</button></>}
      {matches.slice(0,limit).map(d => {
        const open = selected === d.id
        const list = dishPreview(d,portions)
        const photo = !d.has_photo && !(d.version > 1) && dishPhoto(d.id)
        const favourite = saved.includes(d.id)
        return <article key={d.id}>
          <div className="dish-heading">
          <button type="button" className="dish-title" aria-expanded={open}
            onClick={() => setSelected(open ? null : d.id)}>
            {photo && !open && <img src={photo.src} alt="" loading="lazy" />}
            <span>{d.name}<small>{d.category} · ~{d.minutes} мин · {d.difficulty}</small>
            {d.has_photo && !open && <small>Фото в рецепте</small>}
            <small>{open ? 'Свернуть рецепт' : 'Показать состав'}</small></span>
          </button>
          <button type="button" className="dish-star" aria-label={'В избранное: '+d.name}
            aria-pressed={favourite} onClick={() => toggle(d.id)}>{favourite ? '★' : '☆'}</button>
          </div>
          {open && <>
            <h4>Ингредиенты · порций: {portions}</h4>
            {list.map(i => <div key={i.name} className="dish-row">
              <span>{i.name}</span><b>{i.amount.toLocaleString('ru-RU')} {i.unit}</b></div>)}
            {list.some(i => i.unit === 'шт' && !Number.isInteger(i.amount)) &&
              <p>Есть доля штуки. При покупке проверьте, сколько целых штук нужно.</p>}
            <p>Примерный состав без воды и приправ по вкусу. Можно изменить до сохранения.</p>
            <DishDetails groupId={groupId} dish={d} portions={portions} photo={photo} />
            <button type="button" className="dish-choose"
              onClick={() => onChoose(dishDraft(d,portions,day))}>Выбрать для плана</button>
          </>}
        </article>
      })}
      {matches.length > limit && <button type="button" onClick={() => setLimit(limit+5)}>Показать ещё</button>}
    </>}
  </section>
}
