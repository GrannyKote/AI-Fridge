import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { mealsApi, shoppingApi } from '../api/client.js'
import { RecipeSchedule } from './RecipeSchedule.jsx'
import { DishCatalog } from './DishCatalog.jsx'
import { useAuth } from '../auth/useAuth.js'
import { draftKey, readDraft, writeDraft } from '../lib/formDraft.js'
import { DraftChoice } from './DraftChoice.jsx'
import { MealWeek } from './MealWeek.jsx'
import { CookingHistory } from './CookingHistory.jsx'
import { ServingFields } from './ServingFields.jsx'
import { servingInput } from '../lib/servings.js'
import { WeeklyPlanner } from './WeeklyPlanner.jsx'
import { Link } from 'react-router-dom'
import { MealExtras } from './MealExtras.jsx'
import { canSaveMeal, mealPayload, mealScreen, recipeCopy } from '../lib/mealEditor.js'
import { cookingPlan, selectedMeals } from '../lib/calendarDays.js'
import { recipeText } from '../lib/recipeText.js'
import { Replenishment } from './Replenishment.jsx'
import { mealNeeds, purchaseDraft } from '../lib/mealNeeds.js'
import { planSupply } from '../lib/planSupply.js'
import { MenuPurchases } from './MenuPurchases.jsx'
import { notifyPurchaseChanged, usePurchaseChanged } from '../lib/purchaseEvents.js'
import '../styles/meals.css'

function StockCheck({ groupId, group, history, projection, onSaved, onAdd }) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function save(event) {
    event.preventDefault()
    const form = event.currentTarget
    const values = new FormData(form)
    const state = event.nativeEvent.submitter?.value || 'confirmed'
    const number = values.get('amount')
    if (state === 'confirmed' && !number) { setError('Укажите количество или ноль'); return }
    setBusy(true)
    setError('')
    try {
      const saved = await mealsApi.review(groupId, {name:group.name, unit:group.unit, state,
        threshold:history[0]?.threshold ?? null,
        amount:state === 'confirmed' ? Number(number) : null,
        best_before:state === 'confirmed' && Number(number) > 0 ? values.get('date') || null : null})
      onSaved(saved)
      form.reset()
    } catch (e) { setError(e.message) }
    finally { setBusy(false) }
  }
  function label(r) {
    if (!r) return 'Остаток не проверен'
    if (r.state === 'unknown') return 'Остаток неизвестен'
    if (r.state === 'stale') return 'Остаток устарел'
    return (r.changed ? 'Данные изменились, было: ' : 'Подтверждено: ') +
      r.amount + ' ' + r.unit + (r.best_before ? ' до ' + r.best_before : '')
  }
  const result = planSupply(group, history[0], day(0), projection)
  return <>
    <p>{result.reason || ((result.automatic ? 'По данным кладовой: ' : 'Учтено: ') +
      result.used.toLocaleString('ru-RU',{maximumFractionDigits:6}) + ' ' + group.unit +
      ' · Докупить: ' + result.missing.toLocaleString('ru-RU', {maximumFractionDigits:6}) + ' ' + group.unit)}</p>
    {result.missing > 0 && <button onClick={() => onAdd(purchaseDraft(group, result.missing))}>
      В список покупок
    </button>}
    <details>
    <summary>{result.automatic ? 'Сверить вручную' : label(history[0]) + ' · Сверить'}</summary>
    <form onSubmit={save}>
      <small>Для расчёта, без изменения кладовой. Если продукта нет, укажите 0.</small>
      <label>В наличии, {group.unit}<input type="number" name="amount" min="0" step="any" /></label>
      <label>Годен до<input type="date" name="date" /></label>
      <button disabled={busy} value="confirmed">Подтвердить</button>
      <button disabled={busy} value="unknown" formNoValidate>Не знаю</button>
      <button disabled={busy} value="stale" formNoValidate>Устарело</button>
      {error && <p role="alert">{error}</p>}
    </form>
    {history.map(r => <small key={r.id}>{new Date(r.checked_at).toLocaleString('ru-RU')} · {label(r)}</small>)}
    </details>
  </>
}

function Needs({ rows, groupId, reviews, projection, onSaved, onAdd }) {
  const { needs, incomplete } = mealNeeds(rows)
  const show = (n, u) => n == null ? 'уточните количество' :
    n.toLocaleString('ru-RU', {maximumFractionDigits:6}) + ' ' + u
  if (!needs.length && !incomplete.length) return null
  return <article>
    <strong>На все блюда за период</strong>
    {!!needs.length && <MenuPurchases groupId={groupId} needs={needs} reviews={reviews}
      today={day(0)} projection={projection} />}
    {!!incomplete.length && <p>Не указан состав: {incomplete.join(', ')}</p>}
    {needs.map(g => <div key={g.id}>
      <p>{g.name}: {show(g.total,g.unit)}</p>
      {g.incompatible && <small>Разные единицы: уточните пересчёт</small>}
      {g.parts.map((p,n) => <small key={n}>{p.meal} · {p.date.split('-').reverse().join('.')} · {show(p.amount,g.unit)}</small>)}
      <StockCheck groupId={groupId} group={g} projection={projection} onSaved={onSaved} onAdd={onAdd}
        history={reviews.filter(r => r.unit === g.unit && r.name.trim().replace(/\s+/g,' ').toLowerCase() === g.key)} />
    </div>)}
  </article>
}

function Cook({row, groupId}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function confirm(event) {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    const amounts = values.getAll('amount')
    setBusy(true)
    try {
      await mealsApi.cook(groupId, row, amounts, servingInput(values))
      notifyPurchaseChanged()
    } catch (e) { setError(e.message) }
    finally { setBusy(false) }
  }
  return <details>
    <summary>Приготовить</summary>
    <form onSubmit={confirm}>
      <p>Проверьте расход. Укажите 0 для пропущенного ингредиента. Сначала спишутся партии с ближайшим сроком годности.</p>
      {row.ingredients.map((item,n) => <label key={n}>{item.name}, {item.unit}
        <input type="number" name="amount" required min="0" step="any" defaultValue={row.amounts[n] ?? ''} />
      </label>)}
      {error && <p role="alert">{error}</p>}
      <ServingFields planned={row.portions} />
      <button disabled={busy}>Подтвердить расход</button>
    </form>
  </details>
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

function RecipeImport({onApply, locked, text, setText}) {
  const result = recipeText(text)
  return <details>
    <summary>Разобрать рецепт</summary>
    <label>Текст с фото или из заметок, один ингредиент на строку
      <textarea rows={5} maxLength={16000} placeholder={'На 4 порции\nРис 300 г'}
        value={text} onChange={event => setText(event.target.value)} />
    </label>
    {text && <>
      <p>Распознано: {result.ingredients.length}. Порций: {result.base_portions || 'укажите вручную'}.</p>
      {result.skipped.map((line,n) => <p key={n}>Не перенесено: {line}</p>)}
      {locked ? <p>Чтобы не заменить внесённые ингредиенты, импорт доступен только для пустого состава.</p> :
        <button type="button" disabled={!result.ingredients.length} onClick={() => onApply(result)}>
          Перенести в черновик
        </button>}
    </>}
  </details>
}

function RecipeDetails({row}) {
  if (!row.photo && !row.instructions) return null
  return <details>
    <summary>{[row.photo && 'Фото',row.instructions && 'Как приготовить'].filter(Boolean).join(' · ')}</summary>
    {row.photo && <img loading="lazy" src={row.photo} alt={row.name} style={{maxWidth:'100%',height:'auto'}} />}
    {row.instructions && <p style={{whiteSpace:'pre-wrap'}}>{row.instructions}</p>}
  </details>
}

function FamilyRecipes({recipes, onChoose}) {
  const [query,setQuery] = useState('')
  const matches = recipes.filter(r => r.name.toLowerCase().includes(query.trim().toLowerCase()))
  return <details>
    <summary>Мои рецепты · {recipes.length}</summary>
    <label>Название рецепта<input type="search" value={query} onChange={e => setQuery(e.target.value)} /></label>
    <small>Изменения в копии не затронут исходный рецепт.</small>
    {!matches.length && <p>Рецептов с таким названием нет.</p>}
    {matches.map(row => <article key={row.meal_id}>
      <strong>{row.name}</strong>
      <small>Порций: {row.portions} · №{row.meal_id}</small>
      <RecipeDetails row={row} />
      <button type="button" onClick={() => onChoose(row)}>В план с правками</button>
    </article>)}
  </details>
}

export function MealCalendar(props) {
  const { user } = useAuth()
  const scope = draftKey(user, props.groupId, 'meal')
  return <CalendarEditor key={scope} {...props} storageKey={scope} />
}

function CalendarEditor({ groupId, onAdd, storageKey, defaultOpen = false, initialCatalogOpen = false,
  allowPlanner = false, initialPlanner = '' }) {
  const [planner,setPlanner] = useState(initialPlanner)
  const [weekResult,setWeekResult] = useState(null)
  const [start, setStart] = useState(() => day(0))
  const [end, setEnd] = useState(() => day(6))
  const [selected, selectDay] = useState('')
  const [draft, showDraft] = useState(null)
  const currentDraft = useRef(null)
  function edit(value) {
    currentDraft.current = value
    showDraft(value)
  }
  const [savedDraft, setSavedDraft] = useState(() => readDraft(storageKey))
  const [storageError, setStorageError] = useState(false)
  const [catalogOpen, setCatalogOpen] = useState(initialCatalogOpen)
  const [photoBusy, setPhotoBusy] = useState(false)
  const screen = mealScreen(draft,catalogOpen,start,end)
  const editor = useRef(null)
  const catalog = useRef(null)
  const catalogButton = useRef(null)
  const previousScreen = useRef(null)
  useLayoutEffect(() => {
    const previous = previousScreen.current
    previousScreen.current = screen
    if (screen === 'calendar') {
      if (previous === 'catalog') catalogButton.current?.focus()
      return
    }
    const target = screen === 'catalog' ? catalog.current : editor.current
    target?.focus({preventScroll:true})
    target?.scrollIntoView({block:'start'})
  }, [screen])
  function setDraft(value) {
    if (typeof value === 'function' && !currentDraft.current) return
    const next = typeof value === 'function' ? value(currentDraft.current) : value
    setStorageError(!writeDraft(storageKey, next))
    setSavedDraft(next)
    edit(next)
  }
  const [rows, setRows] = useState(null)
  const [recipes, setRecipes] = useState([])
  const [reviews, setReviews] = useState([])
  const [projection, setProjection] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [revision, refresh] = useState(0)
  const [open, setOpen] = useState(defaultOpen || initialCatalogOpen)
  const visible = selectedMeals(rows,selected)
  function range(from,to) {
    setWeekResult(null)
    setStart(from)
    setEnd(to)
    selectDay('')
    if (from !== start || to !== end) setRows(null)
    setError('')
  }
  usePurchaseChanged(() => { setRows(null); refresh(v => v + 1) })
  useEffect(() => {
    if (!open || planner || !start || !end || start > end) return
    let active = true
    setProjection(null)
    shoppingApi.planNeeds(groupId,start,end).then(data => {
      if (active) setProjection(data)
    }).catch(() => { if (active) setProjection([]) })
    Promise.all([mealsApi.list(groupId, start, end), mealsApi.recipes(groupId),
      mealsApi.reviews(groupId)]).then(([data, saved, checks]) => {
      if (active) { setRows(cookingPlan(data)); setRecipes(saved); setReviews(checks) }
    }).catch(e => { if (active) setError(e.message) })
    return () => { active = false }
  }, [open, groupId, start, end, revision, planner])

  async function submit(row, cancel = false) {
    if (!cancel && !canSaveMeal(row,busy,photoBusy)) return
    setBusy(true)
    setError('')
    try {
      if (cancel) await mealsApi.cancel(groupId, row)
      else {
        await mealsApi.save(groupId, row, mealPayload(row))
        const target = row.planned_at.slice(0, 10)
        if (!start || !end || target < start || target > end) range(target,target)
        if (selected) selectDay(target)
      }
      if (!cancel) setDraft(null)
      notifyPurchaseChanged()
    } catch (e) { setError(e.message) }
    finally { setBusy(false) }
  }

  function ingredient(index, patch) {
    setDraft({...draft, ingredients:draft.ingredients.map((i, n) => n === index ? {...i, ...patch} : i)})
  }

  if (planner) return <WeeklyPlanner groupId={groupId} initialMode={planner}
    start={selected || start} today={day(0)} onClose={() => setPlanner('')}
    onChoose={row => {
      if (savedDraft && !window.confirm('Заменить незавершённый черновик выбранным блюдом?')) return
      setDraft(row)
      setPlanner('')
    }}
    onSaved={(from,to,result) => {
      range(from,to)
      setWeekResult(result)
      setPlanner('')
      notifyPurchaseChanged()
    }} />

  return <details id="meal-plan" className="meals" open={open} onToggle={e => setOpen(e.currentTarget.open)}>
    <summary>План блюд</summary>
    {screen === 'catalog' && <DishCatalog key={groupId} sectionRef={catalog}
      groupId={groupId} day={selected || start} onClose={() => setCatalogOpen(false)}
      onChoose={row => {
        if (savedDraft && !window.confirm('Заменить незавершённый черновик блюдом из каталога?')) return
        setDraft(row)
        setCatalogOpen(false)
      }} />}
    {screen === 'calendar' && <>
    {weekResult && <p role="status">Блюд сохранено: {weekResult.created}. Добавлено в покупки: {weekResult.added}.
      {!!weekResult.added && <> <Link to="/shopping">Проверить список</Link></>}</p>}
    {allowPlanner && <div className="weekly-modes">
      <button type="button" disabled={busy} onClick={() => setPlanner('stock')}>По запасам</button>
      <button type="button" disabled={busy} onClick={() => setPlanner('week')}>Меню на неделю</button>
    </div>}
    <p>Сохранение блюда не меняет покупки. Под блюдами отметьте нужные ингредиенты и нажмите «Добавить в покупки».</p>
    <div className="meals-range">
      <label>С<input type="date" value={start} onChange={e => range(e.target.value,end)} /></label>
      <label>По<input type="date" value={end} onChange={e => range(start,e.target.value)} /></label>
    </div>
    {(!start || !end || start > end) && <p>Проверьте даты периода</p>}
    {!draft && start && end && start <= end && <MealWeek start={start} end={end} today={day(0)}
      selected={selected} rows={rows} onSelect={selectDay} onRange={range} />}
    {open && !draft && start && end && start <= end && <CookingHistory groupId={groupId}
      start={selected || start} end={selected || end} revision={revision} />}
    </>}
    {error && <p role="alert">{error} <button disabled={photoBusy || busy} onClick={() => {
      edit(null); setError(''); refresh(v => v + 1)
    }}>Обновить</button></p>}
    {storageError && <p role="alert">Не удалось обновить черновик на устройстве.</p>}
    {draft ? <form ref={editor} tabIndex={-1} aria-label="Редактор блюда" style={{scrollMarginTop:'16px'}}
      onSubmit={e => { e.preventDefault(); submit(draft) }}>
      {!draft.id && <RecipeImport locked={!!draft.ingredients?.length}
        text={draft.importText || ''} setText={importText => setDraft({...draft, importText})}
        onApply={({ingredients, base_portions}) => setDraft({...draft, ingredients, base_portions})} />}
      {!draft.id && recipes.length > 0 && <label>Из моих рецептов
        <select disabled={busy || photoBusy} value="" onChange={e => {
          const r = recipes.find(x => x.meal_id === Number(e.target.value))
          if (r && (!savedDraft || window.confirm('Заменить текущий черновик копией рецепта?')))
            setDraft(recipeCopy(r,draft.planned_at))
        }}>
          <option value="">Выберите рецепт</option>
          {recipes.map(r => <option key={r.meal_id} value={r.meal_id}>{r.name} · №{r.meal_id}</option>)}
        </select>
      </label>}
      <label>Блюдо<input required maxLength={120} value={draft.name}
        onChange={e => setDraft({...draft, name:e.target.value})} /></label>
      <label>Когда готовить<input required type="datetime-local" value={draft.planned_at}
        onChange={e => setDraft({...draft, planned_at:e.target.value})} /></label>
      <label>Порции{draft.cooking_days > 1 ? ' на все дни' : ''}<input required type="number" min="1" max="1000" value={draft.portions}
        onChange={e => setDraft({...draft, portions:e.target.value})} /></label>
      <label>На сколько дней готовить<select value={draft.cooking_days || 1}
        onChange={e => setDraft({...draft,cooking_days:Number(e.target.value)})}>
        <option value="1">Один день, без заготовки</option>
        {[2,3,4,5,6,7].map(n => <option key={n} value={n}>{n} дн.</option>)}
      </select></label>
      {draft.cooking_days > 1 && <small>Укажите общее число порций. Продукты спишутся только при подтверждении готовки. Срок хранения проверьте отдельно.</small>}
      {draft.ingredients?.length > 0 && <label>На сколько порций указан состав?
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
      <MealExtras groupId={groupId} draft={draft} setDraft={setDraft}
        busy={photoBusy} setBusy={setPhotoBusy} saving={busy} />
      {!!draft.ingredients?.length && !recipes.some(r => r.meal_id === draft.id) &&
        <label><input type="checkbox" checked={!!draft.save_recipe}
          onChange={e => setDraft({...draft, save_recipe:e.target.checked})} />Сохранить как новый рецепт</label>}
      <button disabled={!canSaveMeal(draft,busy,photoBusy)}>{photoBusy ? 'Обработка фото…' : 'Сохранить'}</button>
      {savedDraft && !storageError && <small>Черновик сохранён на этом устройстве</small>}
      <button disabled={busy || photoBusy} type="button" onClick={() => edit(null)}>Назад</button>
      {savedDraft && <button disabled={busy || photoBusy} type="button" onClick={() => setDraft(null)}>Удалить черновик</button>}
    </form> : <>
      {savedDraft ? <DraftChoice saved={savedDraft} onResume={() => {
        edit(savedDraft); setCatalogOpen(false)
      }} onDiscard={() => setDraft(null)} /> : <>
      {screen === 'calendar' && <button ref={catalogButton} disabled={busy || !start || !end || start > end}
        onClick={() => setCatalogOpen(true)}>Выбрать из каталога</button>}
      <button disabled={busy || !start || !end || start > end}
        onClick={() => {setCatalogOpen(false); edit({name:'', planned_at:(selected || start)+'T18:00', portions:2})}}>Добавить вручную</button>
      {!!recipes.length && start && end && start <= end && <FamilyRecipes recipes={recipes}
        onChoose={row => { setCatalogOpen(false); setDraft(recipeCopy(row,(selected || start)+'T18:00')) }} />}
      </>}
      {!!recipes.length && start && end && start <= end && <RecipeSchedule groupId={groupId}
        key={start + end} recipes={recipes} start={start} end={end} onSaved={notifyPurchaseChanged} />}
      {visible?.length === 0 && <p>{selected ? 'На этот день блюд пока нет' : 'На эти дни блюд пока нет'}</p>}
      {visible?.map(row => <article key={row.id}>
        <strong>{row.name}{row.cancelled && ' · Отменено'}</strong>
        <p>{describe(row)}</p>
        {row.cooking_days > 1 && <small>Заготовка на {row.cooking_days} дн. · указаны все порции</small>}
        <RecipeDetails row={row} />
        {row.ingredients?.map((i,n) => <small key={n}>{i.name}: {row.amounts[n] == null
          ? 'уточните количество' : row.amounts[n].toLocaleString('ru-RU', {maximumFractionDigits:6}) + ' ' + i.unit}</small>)}
        {row.version > 1 && <small>Исходно: {row.original.name}, {describe(row.original)}</small>}
        {row.cooked && <p>Приготовлено · Расход учтён
          {' · '}<Link to="/menu?ready=1">Готовые блюда и порции</Link></p>}
        {!row.cancelled && !row.cooked && <div>
          {!!row.ingredients?.length && <Cook key={row.version} row={row} groupId={groupId} />}
          <button disabled={busy || !!savedDraft} onClick={() => edit(row)}>Изменить</button>
          <button disabled={busy} onClick={() => {
            if (window.confirm('Отменить блюдо «' + row.name + '»?')) submit(row, true)
          }}>Отменить блюдо</button>
        </div>}
      </article>)}
      {rows && <Needs rows={rows} groupId={groupId} reviews={reviews} projection={projection} onAdd={onAdd}
        onSaved={notifyPurchaseChanged} />}
      {rows && <Replenishment groupId={groupId} reviews={reviews} today={day(0)} onAdd={onAdd}
        onSaved={notifyPurchaseChanged} />}
    </>}
  </details>
}
