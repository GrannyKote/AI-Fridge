import { useEffect, useRef, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { request } from '../api/client.js'
import { toDisplayDate } from '../lib/pantry.js'
import { shiftDay } from '../lib/calendarDays.js'
import { portionsText, servingInput, dayEntries, nearDeadline, familyDay } from '../lib/servings.js'
import { useMealMembers } from '../lib/mealMembers.js'
import { useReadyMeals } from '../lib/useReadyMeals.js'
import { notifyPurchaseChanged } from '../lib/purchaseEvents.js'
import { ServingFields } from './ServingFields.jsx'
import { ReadyVoiceDraft } from './ReadyVoiceDraft.jsx'
import { MealBuddy } from './MealBuddy.jsx'
import { MealDay } from './MealDay.jsx'
import '../styles/servings.css'

function RecentMeals({ groupId, onRepeat }) {
  const [rows, setRows] = useState(null)
  const [error, setError] = useState('')
  const [attempt, retry] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    request('/groups/' + groupId + '/meals/recent', {signal})
      .then(data=>{ if (!signal.aborted) setRows(data) })
      .catch(err=>{ if (!signal.aborted) setError(err.message) })
    return () => controller.abort()
  }, [groupId, attempt])
  if (error) return <p role="alert">{error} <button type="button"
    onClick={()=>{setError('');retry(n=>n+1)}}>Обновить</button></p>
  if (!rows) return <p role="status">Загружаем недавние блюда…</p>
  if (!rows.length) return <p>Здесь появятся блюда, которые вы уже готовили или добавляли.</p>
  return rows.map(row=><div key={row.id} className="ready-line ready-entry">
    <div style={{flex:'1 1 100px'}}><strong>{row.name}</strong>
      {row.total_g && <small>{row.total_g} г · порция {row.serving_g} г</small>}
    </div>
    <button type="button" aria-label={'Повторить: ' + row.name} data-testid={'repeat-meal-' + row.id}
      onClick={e=>onRepeat(row, e.currentTarget)}>Повторить</button>
  </div>)
}

export function ReadyForm({ groupId, initial, onDone, onClose }) {
  const [name, setName] = useState(initial.name ?? '')
  const [expiry, setExpiry] = useState('')
  const [weights, setWeights] = useState({total_g:initial.total_g ?? '', serving_g:initial.serving_g ?? ''})
  const [operationId] = useState(()=>'prepared_' + crypto.getRandomValues(new Uint32Array(4)).join('_'))
  const pending = useRef(false)
  const form = useRef(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    form.current.focus({preventScroll:true})
    form.current.scrollIntoView({block:'start'})
  }, [])
  function applyVoice(draft) {
    setName(draft.name)
    setWeights({total_g:draft.total_g, serving_g:draft.serving_g})
    setError('')
    setExpiry('')
    form.current.elements.best_before.focus()
  }
  async function save(e) {
    e.preventDefault()
    if (pending.current) return
    const values = new FormData(e.currentTarget)
    pending.current = true
    setBusy(true)
    try {
      const name = values.get('name').trim()
      if (!name) throw new Error('Укажите название блюда.')
      const body = { name, operation_id:operationId, ...servingInput(values) }
      if (!body.best_before) throw new Error('Укажите срок годности нового блюда.')
      await request('/groups/' + groupId + '/meals/prepared', { method: 'POST', body })
      onDone(body.best_before < familyDay()
        ? '«' + name + '»: срок истёк. Блюдо сохранено вне плана питания.'
        : '«' + name + '» в календаре. Теперь видно, сколько осталось на каждый день.')
    } catch (err) {
      pending.current = false
      setBusy(false)
      setError(err.message)
    }
  }
  return <form ref={form} tabIndex={-1} aria-labelledby="prepared-form-heading"
    onSubmit={save} className="ready-form" autoComplete="off" style={{scrollMarginTop:90}}>
    <strong id="prepared-form-heading">{initial.id ? 'Повторить блюдо' : 'Готовое блюдо'}</strong>
    <small>Для уже приготовленного. Продукты из кладовой не спишутся.</small>
    {initial.id && <small>Проверьте вес и укажите новый срок годности.</small>}
    <ReadyVoiceDraft onDraft={applyVoice} disabled={busy} />
    <label>Название блюда<input required name="name" maxLength={120} value={name}
      onChange={e=>setName(e.target.value)} placeholder="Например, овсяная каша" /></label>
    <ServingFields requiredWeight weights={weights} onWeightsChange={setWeights}
      expiry={expiry} onExpiryChange={setExpiry} />
    {error && <p role="alert">{error}</p>}
    <button disabled={busy} className="ready-action">{busy ? 'Добавляем…' :
      expiry && expiry < familyDay() ? 'Сохранить блюдо' : 'Добавить в календарь'}</button>
    <button disabled={busy} type="button" onClick={onClose}>Отмена</button>
  </form>
}

function PortionRow({ groupId, item, today, onDone, reload, member }) {
  const { row, days, warning, priority } = item
  const { people } = useMealMembers()
  const assigned = row.allocations || []
  const [person,setPerson] = useState(member || (assigned.length === 1 ? assigned[0].user_id : ''))
  const [saved,setSaved] = useState(false)
  const eligible = nearDeadline(row.best_before,today)
  const schedule = member == null ? days : dayEntries([item],member)
  const [amount, setAmount] = useState(1)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const canLog = !!row.best_before && priority !== 1
  const valid = Number.isInteger(+amount) && +amount > 0 && +amount <= row.remaining
  const value = row.remaining_g != null ? Math.min(row.remaining_g, +amount * row.serving_g) : null
  async function save(action, form) {
    if (busy) return
    setBusy(true)
    try {
      const body = { version: row.version, action, amount: +amount }
      if (action === 'eat') {
        if (assigned.length) body.eat_for = Number(person)
        if (eligible && saved) body.saved_by_reminder = true
      }
      if (form) {
        const values = new FormData(form)
        Object.assign(body, servingInput(values))
        body.amount = body.total_g ? Math.ceil(body.total_g / body.serving_g) : +values.get('count')
      }
      if (action === 'clear') Object.assign(body, { action:'count', amount:0 })
      const result = await request('/groups/' + groupId + '/meals/' + row.id + '/portions', { method:'POST', body })
      const note = action === 'eat' ? 'Записано. ' : ''
      onDone(note + '«' + row.name + '»: ' + (result.remaining
        ? 'осталось ' + portionsText(result.remaining, result.remaining_g) + '.' : 'остатка больше нет.'))
    } catch (err) { setError(err.message) }
    finally { setBusy(false) }
  }
  return <article className="ready-item" id={'prepared-' + row.id} tabIndex={-1}
    aria-label={row.name} style={{scrollMarginTop:90}}>
    <div className="ready-line">
      <strong>{row.name}</strong>
      {row.remaining != null && <b>{portionsText(row.remaining, row.remaining_g)}</b>}
    </div>
    <small>{assigned.length ? 'На всю семью' : row.slot} · {row.daily} порц. в день{row.serving_g && ' по ' + row.serving_g + ' г'}
      {row.best_before && ' · годно до ' + toDisplayDate(row.best_before)}</small>
    {warning && <p id={'meal-warning-' + row.id}
      className={'ready-warning' + (priority === 0 ? ' expired' : '')}>{warning}</p>}
    {schedule.length > 0 && <div className="ready-schedule">
      {schedule.slice(0,7).map(d => <span key={d.day}>
        {d.day === today ? 'Сегодня' : toDisplayDate(d.day).slice(0,5)} · {portionsText(d.count,d.grams)}
      </span>)}
      {schedule.length > 7 && <small>Далее до {toDisplayDate(schedule.at(-1).day)}</small>}
    </div>}
    {canLog && assigned.length > 0 && <label>Кто съел?
      <select value={person} onChange={e=>{setPerson(e.target.value);setSaved(false)}}>
        <option value="">Выберите участника</option>
        {assigned.map(a=>{
          const who = people.find(p=>p.id === a.user_id)
          return who && <option key={a.user_id} value={a.user_id}>{who.name} · {a.slot} · {a.daily} порц.</option>
        })}
      </select>
    </label>}
    {canLog && eligible && row.remaining != null && <label className="save-confirm">
      <input type="checkbox" checked={saved} onChange={e=>setSaved(e.target.checked)} />
      Без напоминания пришлось бы выбросить
      <small>Необязательно. Учитывается при нажатии «Съели» как оценка семьи.</small>
    </label>}
    {row.remaining != null && <div className="ready-controls">
      <label>Порций<input type="number" min="1" max={row.remaining} value={amount} onChange={e=>{setAmount(e.target.value);setSaved(false)}} /></label>
      {canLog && <button type="button" className={priority === 0 ? 'ready-log' : 'ready-action'}
        aria-describedby={warning ? 'meal-warning-' + row.id : undefined} disabled={busy || !valid ||
          (!!assigned.length && !people.some(p=>p.id===Number(person)))} onClick={()=>save('eat')}>
        Съели{valid && value != null ? ' ' + value + ' г' : ''}</button>}
      <button type="button" disabled={busy || !valid} onClick={()=>{
        if (window.confirm('Отметить как выброшенное: ' + portionsText(amount,value) + '?')) save('discard')
      }}>Выбросили</button>
    </div>}
    <details open={row.remaining == null || !row.best_before}>
      <summary>{row.remaining == null ? 'Записать остаток' : 'Сверить остаток и план'}</summary>
      <form onSubmit={e=>{e.preventDefault(); save('count', e.currentTarget)}}>
        <ServingFields row={row} planned={row.planned} requiredWeight={!!row.remaining_g} />
        <button disabled={busy}>Сохранить остаток</button>
        <button type="button" disabled={busy} onClick={()=>{
          if (window.confirm('Подтвердить нулевой остаток без записи о приёме пищи?')) save('clear')
        }}>Ничего не осталось</button>
      </form>
    </details>
    {error && <p role="alert">{error} <button type="button" onClick={reload}>Обновить</button></p>}
  </article>
}

function EatingWeek({ items, today, member }) {
  const [selected, setSelected] = useState(today)
  const offset = Math.max(0, Math.floor((Date.parse(selected) - Date.parse(today)) / 604800000)) * 7
  const dates = Array.from({length:7}, (_,i) => shiftDay(today, offset + i))
  const entries = dayEntries(items, member)
  const weekday = new Intl.DateTimeFormat('ru-RU', {weekday:'short', timeZone:'UTC'})
  return <section className="ready-week" aria-label="Календарь приёмов пищи">
    <div className="ready-line">
      <button aria-label="Назад на неделю" disabled={!offset} onClick={()=>setSelected(shiftDay(dates[0],-7))}>‹</button>
      <button onClick={()=>setSelected(today)}>{offset ? 'К сегодняшнему дню' : 'Ближайшие 7 дней'}</button>
      <button aria-label="Вперёд на неделю" disabled={!entries.some(e=>e.day>dates[6])}
        onClick={()=>setSelected(shiftDay(dates[0],7))}>›</button>
    </div>
    <div className="ready-days">
      {dates.map(date => {
        const count = new Set(entries.filter(e=>e.day===date).map(e=>e.row.id)).size
        return <button aria-pressed={date===selected} aria-current={date===today ? 'date' : undefined}
          aria-label={toDisplayDate(date) + ', блюд: ' + count} key={date} onClick={()=>setSelected(date)}>
          {weekday.format(new Date(date))}<b>{date.slice(-2)}</b><i className={count ? 'has-food' : ''} />
        </button>
      })}
    </div>
    <h3>{selected === today ? 'Сегодня, ' : ''}{toDisplayDate(selected)}</h3>
    <MealDay entries={entries} day={selected} member={member} />
  </section>
}

export function Leftovers({ groupId, initialAdd }) {
  const [draft, setDraft] = useState(initialAdd ? {} : null)
  const [recent, setRecent] = useState(false)
  const opener = useRef(null)
  const addButton = useRef(null)
  const { hash, key } = useLocation()
  const focused = useRef(null)
  const { today, items, activity = [], error, reload, loading } = useReadyMeals()
  const { people } = useMealMembers()
  const [member,setMember] = useState(null)
  const visible = member == null ? items : items.filter(i=>i.row.allocations?.some(a=>a.user_id===member))
  const [message, setMessage] = useState('')
  useEffect(() => {
    if (loading || error || focused.current === key || !/^#prepared-[1-9]\d*$/.test(hash)) return
    const target = document.getElementById(hash.slice(1))
    if (!target) {
      if (member && items.some(i=>'#prepared-' + i.row.id === hash)) setMember(null)
      return
    }
    focused.current = key
    target.focus({preventScroll:true})
    target.scrollIntoView({block:'start'})
  }, [hash, key, loading, error, items, member])
  function open(row, button) {
    opener.current = button
    setDraft(row)
    setMessage('')
  }
  function close() {
    setDraft(null)
    requestAnimationFrame(()=>(opener.current || addButton.current)?.focus())
  }
  function done(text) {
    setMessage(text)
    notifyPurchaseChanged()
  }
  return <section className="meals ready">
    <div className="ready-line"><h2>Что съесть</h2>
      <button hidden={!!draft} ref={addButton} className="ready-action"
        onClick={e=>open({}, e.currentTarget)}>+ Готовое блюдо</button>
    </div>
    <details hidden={!!draft} open={recent} onToggle={e=>setRecent(e.currentTarget.open)}>
      <summary data-testid="recent-meals" style={{paddingBlock:12}}>Повторить блюдо из недавних</summary>
      {recent && <RecentMeals groupId={groupId} onRepeat={open} />}
    </details>
    {draft && <ReadyForm groupId={groupId} initial={draft} onClose={close} onDone={text=>{
      setMember(null)
      setRecent(false)
      opener.current = null
      close()
      done(text)
    }} />}
    {message && <div className="ready-buddy" role="status"><MealBuddy />{message}</div>}
    {error ? <p role="alert">{error} <button onClick={reload}>Повторить</button></p> :
      loading ? <p role="status">Загрузка…</p> : !items.length && !activity.length ?
        !draft && <div className="ready-buddy">{!message && <MealBuddy />}<div>
          <strong>Что уже есть в холодильнике?</strong>
          <p>Добавьте одно блюдо, и появится план по дням. Можно начать с <Link to="/settings#example">примера</Link>.</p>
        </div></div> : <>
          {people.length > 0 && <label>Чей календарь показать?
            <select value={member ?? ''} onChange={e=>setMember(Number(e.target.value) || null)}>
              <option value="">Вся семья</option>
              {people.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </label>}
          <EatingWeek key={today + ':' + member} items={visible} member={member} today={today} />
          {!!items.length && <><h3>Готовые блюда и порции</h3>
          <p>{member ? 'Показаны только личные назначения. Остаток блюда общий.' : 'Общий план семьи.'}
            {' '}Отмечайте только то, что уже съели. По календарю ничего не списывается.</p>
          {!visible.length && <p>Нет личных назначений. В общем плане откройте «Сверить остаток и план» → «По участникам».</p>}
          {visible.map(item=><PortionRow key={item.row.id + ':' + item.row.version + ':' + member + ':' + today}
            item={item} member={member}
            today={today} groupId={groupId} onDone={done} reload={reload} />)}</>}
        </>}
  </section>
}
