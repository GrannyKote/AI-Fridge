import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { mealsApi, pantryApi, request } from '../api/client.js'
import { familyApi } from '../api/family.js'
import { useAuth } from '../auth/useAuth.js'
import { dishDraft, savedFavourites, searchDishes } from '../lib/dishCatalog.js'
import { draftKey } from '../lib/formDraft.js'
import { shiftDay } from '../lib/calendarDays.js'
import { rankDishes, planWeek } from '../lib/weeklyPlanner.js'
import { participantKey, plannerOptions, weekCommand, weekPrice } from '../lib/weeklyReview.js'
import '../styles/weeklyPlanner.css'

const shortDate = iso => iso.split('-').reverse().join('.')
const amount = n => n.toLocaleString('ru-RU',{maximumFractionDigits:6})
const flip = (list,value) => list.includes(value) ? list.filter(v => v !== value) : [...list,value]

function Goods({rows}) {
  return <ul className="weekly-goods">{rows.map((item,i) => <li key={i}>
    <span>{item.name}</span><b>{amount(item.quantity ?? item.amount)} {item.unit}</b>
    {item.best_before && <small>Годен до {shortDate(item.best_before)}</small>}
    {item.notice && <small className="weekly-warning">{item.notice}</small>}
  </li>)}</ul>
}

function DishSummary({entry}) {
  const {dish,ready,coverage,expiring,missing,reasons,portions} = entry
  return <>
    <strong>{dish.name}</strong>
    <p>{portions} порц. · {ready ? 'Всё есть' : 'В наличии ' + Math.min(99,Math.round(coverage*100)) + '%'}
      {dish.minutes ? ' · ' + dish.minutes + ' мин' : ''}</p>
    {!!expiring.length && <small className="weekly-warning">Скоро истекает срок: {expiring.map(i =>
      i.name + ' до ' + shortDate(i.best_before)).join(', ')}</small>}
    <details>
      <summary>Почему это блюдо · не хватает: {missing.length}</summary>
      {reasons.map((reason,i) => <p key={i}>{reason}</p>)}
      {!!entry.used?.length && <><b>Из кладовой</b><Goods rows={entry.used} /></>}
      {!!missing.length && <><b>Не хватает по данным кладовой</b><Goods rows={missing} /></>}
      <p>{weekPrice(entry.cost)}</p>
      <small>Состав: {dish.ingredients.map(i => i.name).join(', ')}.</small>
      {!!dish.nutrition?.allergens?.length && <small>Возможные аллергены: {dish.nutrition.allergens.join(', ')}.</small>}
    </details>
  </>
}

function Replacement({entry, pinned, onPick}) {
  const [open,setOpen] = useState(false)
  const [query,setQuery] = useState('')
  const [limit,setLimit] = useState(6)
  const matches = open ? searchDishes(entry.alternatives,query) : []
  return <details onToggle={e=>setOpen(e.currentTarget.open)}>
    <summary>Заменить блюдо на {shortDate(entry.date)}</summary>
    {open && <>
      {pinned && <button type="button" onClick={()=>onPick(entry.date,'')}>Вернуть автоподбор</button>}
      <label>Название или ингредиент
        <input type="search" value={query} onChange={e=>{setQuery(e.target.value);setLimit(6)}} />
      </label>
      {!matches.length && <p>Других подходящих блюд нет. Проверьте поиск и фильтры.</p>}
      {matches.slice(0,limit).map(dish=><button type="button" key={dish.id}
        onClick={()=>onPick(entry.date,dish.id)}>{dish.name} · {dish.minutes} мин</button>)}
      {matches.length > limit && <button type="button" onClick={()=>setLimit(n=>n+6)}>Ещё варианты</button>}
    </>}
  </details>
}

function Settings({settings:s, update, members, dishes, mode, today}) {
  const categories = [...new Set(dishes.map(d => d.category).filter(Boolean))]
  const allergens = [...new Set(dishes.flatMap(d => d.nutrition?.allergens || []))].sort()
  const chosen = members.filter(m => s.people.includes(m.user_id))
  const restrictions = [...new Set(chosen.flatMap(m => [...m.exclusions,...m.allergens]))]
  return <>
    <div className="weekly-fields">
      <label>{mode === 'week' ? 'Начало недели' : 'День готовки'}
        <input type="date" min={today} required value={s.start} onChange={e => update({start:e.target.value})} /></label>
      <label>Человек<input type="number" required min="1" max="100" value={s.portions}
        onChange={e => update({portions:e.target.value})} /></label>
      {mode === 'week' && <>
        <label>Готовить на<select value={s.batchDays} onChange={e => update({batchDays:e.target.value})}>
          <option value="1">Один день</option><option value="2">Два дня</option><option value="3">Три дня</option>
        </select></label>
        <label>На докупку, ₽<input type="number" min="0" max="1000000000" step="0.01" placeholder="Без лимита"
          value={s.budget} onChange={e => update({budget:e.target.value})} /></label>
      </>}
    </div>
    <details>
      <summary>Участники: {chosen.length} из {members.length} · ограничения: {restrictions.length}</summary>
      <small>По умолчанию учитываем всех. Для гостей увеличьте число порций и укажите их ограничения отдельно.</small>
      {members.map(m => <label key={m.user_id}>
        <input type="checkbox" checked={s.people.includes(m.user_id)}
          onChange={() => update({people:flip(s.people,m.user_id)})} /> {m.login}
        {!!m.preferences.length && <small>Предпочтения: {m.preferences.join(', ')}</small>}
        {!!m.exclusions.length && <small>Без: {m.exclusions.join(', ')}</small>}
        {!!m.allergens.length && <small>Аллергены: {m.allergens.join(', ')}</small>}
      </label>)}
      <Link to="/settings#family">Настройки семьи</Link>
    </details>
    {!!restrictions.length && <small>Исключаем для семьи: {restrictions.join(', ')}</small>}
    <details>
      <summary>Фильтры и дополнительные исключения</summary>
      <div className="weekly-fields">
        <label>Приём пищи<select value={s.category} onChange={e => update({category:e.target.value})}>
          <option value="">Любой</option>{categories.map(c => <option key={c}>{c}</option>)}
        </select></label>
        <label>Время<select value={s.minutes} onChange={e => update({minutes:e.target.value})}>
          <option value="">Любое</option>{[15,30,45,60].map(n => <option key={n} value={n}>До {n} мин</option>)}
        </select></label>
      </div>
      <label>Сложность<select value={s.difficulty} onChange={e => update({difficulty:e.target.value})}>
        <option value="">Любая</option>{[...new Set(dishes.map(d => d.difficulty).filter(Boolean))].map(v => <option key={v}>{v}</option>)}
      </select></label>
      <label>Не использовать<input value={s.exclude} placeholder="Например, лук, чеснок"
        onChange={e => update({exclude:e.target.value})} /></label>
      <p>Дополнительно исключить аллергены</p>
      {allergens.map(tag => <button key={tag} type="button" aria-pressed={s.avoid.includes(tag)}
        onClick={() => update({avoid:flip(s.avoid,tag)})}>{tag}</button>)}
    </details>
    <label><input type="checkbox" checked={s.readyOnly} onChange={() => update({readyOnly:!s.readyOnly})} /> Только из запасов</label>
    <label><input type="checkbox" checked={s.expiringOnly} onChange={() => update({expiringOnly:!s.expiringOnly})} /> Использовать продукты с близким сроком</label>
    <small>Фильтр не гарантирует безопасность при аллергии. Проверьте состав и маркировку. Просроченное и сомнительные остатки не учитываем.</small>
  </>
}

export function WeeklyPlanner({groupId, initialMode, start, today, onClose, onSaved, onChoose}) {
  const { user } = useAuth()
  const [data,setData] = useState(null)
  const [failed,setFailed] = useState('')
  const [attempt,retry] = useState(0)
  useEffect(() => {
    let live = true
    Promise.all([mealsApi.catalog(groupId),pantryApi.products(groupId),familyApi.get(groupId)])
      .then(([dishes,stock,family]) => {
        if (!live) return
        if (!family.members.length) throw Error('Нет участников семьи.')
        setData({dishes,stock,members:family.members,
          favourites:savedFavourites(draftKey(user,groupId,'favourites'))})
      }).catch(e => { if (live) setFailed(e.message) })
    return () => { live = false }
  },[groupId,user,attempt])
  function reload() { setData(null); setFailed(''); retry(n => n+1) }
  return <section aria-label="Подбор меню" className="meals weekly">
    {data ? <Planner {...{data,groupId,initialMode,start,today,onClose,onSaved,onChoose,reload}} /> : <>
      <button type="button" onClick={onClose}>К календарю</button>
      {failed ? <p role="alert">Не удалось загрузить блюда, запасы или ограничения семьи: {failed}
        <button type="button" onClick={reload}>Повторить</button></p> : <p role="status">Сверяем каталог, запасы и ограничения семьи…</p>}
    </>}
  </section>
}

function Planner({data,groupId,initialMode,start,today,onClose,onSaved,onChoose,reload}) {
  const {dishes,stock,members,favourites} = data
  const [mode,setMode] = useState(initialMode)
  const [settings,setSettings] = useState(() => ({
    start:start >= today ? start : today, portions:members.length, batchDays:1, budget:'',
    people:members.map(m => m.user_id), category:'', minutes:'', difficulty:'', exclude:'',
    avoid:[], readyOnly:false, expiringOnly:false,
  }))
  const [choices,setChoices] = useState(null)
  const [plan,setPlan] = useState(null)
  const [picks,setPicks] = useState({})
  const [preview,setPreview] = useState(null)
  const [limit,setLimit] = useState(5)
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  const results = useRef(null)
  const confirm = useRef(null)
  const alert = useRef(null)
  useEffect(() => {
    if (error) alert.current?.scrollIntoView({block:'nearest'})
    else if (preview) confirm.current?.scrollIntoView({block:'start'})
    else if (choices) results.current?.scrollIntoView({block:'start'})
  },[choices,preview,error])
  function update(patch) {
    setSettings({...settings,...patch})
    setPlan(null); setPreview(null); setChoices(null); setPicks({}); setError(''); setLimit(5)
  }
  function calculate(event) {
    event.preventDefault()
    try {
      const options = plannerOptions(settings,members,favourites)
      setError('')
      setChoices(mode === 'week' ? [] : rankDishes(dishes,stock,{...options,batchDays:1,days:1,budget:undefined}))
      if (mode === 'week') setPlan(planWeek(dishes,stock,options))
      setPreview(null); setPicks({})
    } catch (e) { setError(e.message) }
  }
  function replace(date,id) {
    const next = {...picks}
    if (id) next[date] = Number(id)
    else delete next[date]
    setPicks(next)
    setPlan(planWeek(dishes,stock,plannerOptions(settings,members,favourites,next)))
    setPreview(null); setError('')
  }
  async function send(action) {
    if (busy) return
    setBusy(true); setError('')
    try {
      const current = await familyApi.get(groupId)
      if (participantKey(current.members) !== participantKey(members))
        throw Error('Состав семьи или ограничения изменились. Обновите данные и пересчитайте меню.')
      const body = weekCommand(settings.start,plan.entries,action,preview?.revision,settings.people)
      const response = await request('/groups/'+groupId+'/meals/week',{method:'POST',body})
      if (action === 'preview') setPreview(response)
      else onSaved(settings.start,shiftDay(settings.start,6),response)
    } catch (e) {
      setPreview(null)
      setError(e.message)
    } finally { setBusy(false) }
  }
  return <fieldset disabled={busy}>
    <div className="weekly-head"><h2>Подбор меню</h2><button type="button" onClick={onClose}>К календарю</button></div>
    <div className="weekly-modes">
      {[['stock','По запасам'],['week','На неделю']].map(([key,title]) =>
        <button key={key} type="button" aria-pressed={mode === key} onClick={() => {
          if (key !== mode) { update({}); setMode(key) }
        }}>{title}</button>)}
    </div>
    <p>{mode === 'stock' ? 'Сравните блюда по запасам и недостающим продуктам.' :
      'Один приём пищи в день на семь дней. Заготовка на несколько дней попадёт в план один раз.'}</p>
    <form onSubmit={calculate}>
      <Settings {...{settings,update,members,dishes,mode,today}} />
      <button type="submit" className="weekly-primary">
        {mode === 'stock' ? 'Подобрать блюда' : 'Составить меню'}</button>
    </form>
    {choices && <section ref={results} className="weekly-results">
      {mode === 'stock' ? <>
        <h3>Рейтинг блюд · {choices.length}</h3>
        {!choices.length && <p>Подходящих блюд нет. Проверьте фильтры или уточните запасы.</p>}
        {choices.slice(0,limit).map((entry,i) => <article key={entry.dish.id}>
          <small>№ {i+1}</small>
          <DishSummary entry={entry} />
          <button type="button" onClick={() => onChoose(dishDraft(entry.dish,entry.portions,entry.date))}>
            Открыть в редакторе</button>
        </article>)}
        {choices.length > limit && <button type="button" onClick={() => setLimit(limit+5)}>Ещё 5 блюд</button>}
      </> : plan && <>
        <h3>{shortDate(settings.start)} – {shortDate(shiftDay(settings.start,6))}</h3>
        <strong>Черновик · приготовлений: {plan.entries.length}</strong>
        <p className={plan.overBudget ? 'weekly-warning' : ''}>{weekPrice(plan.cost,settings.budget === '' ? null : Number(settings.budget))}</p>
        <small>Оценка докупки по ценам семьи, без округления до упаковок. Итоговая сверка может изменить список.</small>
        {plan.warnings.map((warning,i) => <p className="weekly-warning" key={i}>{warning}</p>)}
        {!plan.entries.length && <p>Блюд по этим условиям нет. Попробуйте другой приём пищи или проверьте запасы.</p>}
        {plan.entries.map(entry => <article key={entry.date}>
          <small>{shortDate(entry.date)}{entry.days > 1 ? ' · заготовка на ' + entry.days + ' дн.' : ''}</small>
          <DishSummary entry={entry} />
          <Replacement key={entry.dish.id} entry={entry} pinned={picks[entry.date]} onPick={replace} />
        </article>)}
        {!!plan.entries.length && !preview && <>
          <h3>Предварительно докупить · {plan.missing.length}</h3>
          {plan.missing.length ? <Goods rows={plan.missing} /> : <p>По расчёту продуктов достаточно.</p>}
          <button type="button" className="weekly-primary" onClick={() => send('preview')}>Проверить перед сохранением</button>
          <small>Сверим с кладовой и текущим списком. Пока ничего не добавится.</small>
        </>}
        {preview && <section className="weekly-confirm" ref={confirm}>
          <h3>Подтверждение · готовок: {plan.entries.length}</h3>
          <p>{shortDate(settings.start)} – {shortDate(shiftDay(settings.start,6))} · человек: {settings.portions}</p>
          <small>Участники: {members.filter(m => settings.people.includes(m.user_id)).map(m => m.login).join(', ')}</small>
          <strong>К добавлению в покупки: {preview.items.length}</strong>
          <Goods rows={preview.items} />
          {preview.skipped.map((note,i) => <p key={i}>{note}</p>)}
          <small>Выберите действие. Добавление в список не означает покупку или списание продуктов.</small>
          <button type="button" className="weekly-primary" disabled={!preview.items.length} onClick={() => send('shop')}>
            Меню и закупка</button>
          <button type="button" onClick={() => send('save')}>Только меню</button>
          <button type="button" onClick={() => setPreview(null)}>Назад к проверке</button>
        </section>}
      </>}
    </section>}
    {busy && <p role="status">Обрабатываем запрос…</p>}
    {error && <p role="alert" ref={alert}>{error} <button type="button" onClick={reload}>Обновить данные</button></p>}
  </fieldset>
}
