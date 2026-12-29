import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { request } from '../api/client.js'
import { toDisplayDate } from '../lib/pantry.js'
import { shiftDay } from '../lib/calendarDays.js'
import { agenda, familyDay, portionsText, servingInput, slots } from '../lib/servings.js'
import { notifyPurchaseChanged, usePurchaseChanged } from '../lib/purchaseEvents.js'
import { ServingFields } from './ServingFields.jsx'
import { MealBuddy } from './MealBuddy.jsx'
import '../styles/servings.css'

function ReadyForm({ groupId, onDone, onClose }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function save(e) {
    e.preventDefault()
    if (busy) return
    const values = new FormData(e.currentTarget)
    setBusy(true)
    try {
      const name = values.get('name').trim()
      if (!name) throw new Error('Укажите название блюда.')
      const body = { name, ...servingInput(values) }
      await request('/groups/' + groupId + '/meals/prepared', { method: 'POST', body })
      onDone('«' + name + '» в календаре. Теперь видно, сколько осталось на каждый день.')
    } catch (err) { setError(err.message) }
    finally { setBusy(false) }
  }
  return <form onSubmit={save} className="ready-form">
    <strong>Готовое блюдо</strong>
    <small>Для уже приготовленного. Продукты из кладовой не спишутся.</small>
    <label>Название блюда<input required name="name" maxLength={120} placeholder="Например, овсяная каша" /></label>
    <ServingFields requiredWeight />
    {error && <p role="alert">{error}</p>}
    <button disabled={busy} className="ready-action">{busy ? 'Добавляем…' : 'Добавить в календарь'}</button>
    <button disabled={busy} type="button" onClick={onClose}>Отмена</button>
  </form>
}

function PortionRow({ groupId, item, today, onDone, reload }) {
  const { row, days, warning, priority } = item
  const [amount, setAmount] = useState(1)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const usable = row.best_before && row.best_before >= today
  const valid = Number.isInteger(+amount) && +amount > 0 && +amount <= row.remaining
  const value = row.remaining_g != null ? Math.min(row.remaining_g, +amount * row.serving_g) : null
  async function save(action, form) {
    if (busy) return
    setBusy(true)
    try {
      const body = { version: row.version, action, amount: +amount }
      if (form) {
        const values = new FormData(form)
        Object.assign(body, servingInput(values))
        body.amount = body.total_g ? Math.ceil(body.total_g / body.serving_g) : +values.get('count')
      }
      if (action === 'clear') Object.assign(body, { action:'count', amount:0 })
      const result = await request('/groups/' + groupId + '/meals/' + row.id + '/portions', { method:'POST', body })
      const note = action === 'eat' ? 'Готово! ' : ''
      onDone(note + '«' + row.name + '»: ' + (result.remaining
        ? 'осталось ' + portionsText(result.remaining, result.remaining_g) + '.' : 'остатка больше нет.'))
    } catch (err) { setError(err.message) }
    finally { setBusy(false) }
  }
  return <article className="ready-item">
    <div className="ready-line">
      <strong>{row.name}</strong>
      {row.remaining != null && <b>{portionsText(row.remaining, row.remaining_g)}</b>}
    </div>
    <small>{row.slot} · {row.daily} порц. в день{row.serving_g && ' по ' + row.serving_g + ' г'}
      {row.best_before && ' · годно до ' + toDisplayDate(row.best_before)}</small>
    {warning && <p className={'ready-warning' + (priority === 0 ? ' expired' : '')}>{warning}</p>}
    {days.length > 0 && <div className="ready-schedule">
      {days.slice(0,7).map(d => <span key={d.day}>
        {d.day === today ? 'Сегодня' : toDisplayDate(d.day).slice(0,5)} · {portionsText(d.count,d.grams)}
      </span>)}
      {days.length > 7 && <small>Далее до {toDisplayDate(days.at(-1).day)}</small>}
    </div>}
    {row.remaining != null && <div className="ready-controls">
      <label>Порций<input type="number" min="1" max={row.remaining} value={amount} onChange={e=>setAmount(e.target.value)} /></label>
      {usable && <button type="button" className="ready-action" disabled={busy || !valid} onClick={()=>save('eat')}>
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

function EatingWeek({ items, today }) {
  const [selected, setSelected] = useState(today)
  const offset = Math.max(0, Math.floor((Date.parse(selected) - Date.parse(today)) / 604800000)) * 7
  const dates = Array.from({length:7}, (_,i) => shiftDay(today, offset + i))
  const entries = items.flatMap(({row,days}) => days.map(d => ({ ...d, row })))
  const list = entries.filter(e => e.day === selected).sort((a,b) => slots.indexOf(a.row.slot) - slots.indexOf(b.row.slot))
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
        const count = entries.filter(e=>e.day===date).length
        return <button aria-pressed={date===selected} aria-current={date===today ? 'date' : undefined}
          aria-label={toDisplayDate(date) + ', блюд: ' + count} key={date} onClick={()=>setSelected(date)}>
          {weekday.format(new Date(date))}<b>{date.slice(-2)}</b><i className={count ? 'has-food' : ''} />
        </button>
      })}
    </div>
    <h3>{selected === today ? 'Сегодня, ' : ''}{toDisplayDate(selected)}</h3>
    {!list.length && <p>На этот день готовых порций в плане нет.</p>}
    {list.map(({row, count, grams})=><div className="ready-line ready-entry" key={row.id}>
      <div><small>{row.slot}</small><strong>{row.name}</strong></div>
      <b>{portionsText(count, grams)}</b>
    </div>)}
  </section>
}

export function Leftovers({ groupId, initialAdd }) {
  const [adding, setAdding] = useState(initialAdd)
  const [today, setToday] = useState(familyDay)
  const [revision, refresh] = useState(0)
  const [rows, setRows] = useState(null)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const reload = () => refresh(n=>n+1)
  usePurchaseChanged(reload)
  useEffect(() => {
    const tick = () => setToday(familyDay())
    const timer = setInterval(tick, 60000)
    window.addEventListener('focus', tick)
    return () => { clearInterval(timer); window.removeEventListener('focus', tick) }
  }, [])
  useEffect(() => {
    let live = true
    setError('')
    request('/groups/' + groupId + '/meals/leftovers')
      .then(data => { if(live) setRows(data) })
      .catch(e => { if(live) setError(e.message) })
    return () => { live = false }
  }, [groupId,today,revision])
  const items = agenda(rows || [], today)
  function done(text) {
    setAdding(false)
    setMessage(text)
    setRows(null)
    notifyPurchaseChanged()
  }
  return <section className="meals ready">
    <div className="ready-line"><h2>Что съесть</h2>
      {!adding && <button className="ready-action" onClick={()=>{setAdding(true);setMessage('')}}>+ Готовое блюдо</button>}
    </div>
    {adding && <ReadyForm groupId={groupId} onClose={()=>setAdding(false)} onDone={done} />}
    {message && <div className="ready-buddy" role="status"><MealBuddy />{message}</div>}
    {error ? <p role="alert">{error} <button onClick={reload}>Повторить</button></p> :
      rows == null ? <p role="status">Загрузка…</p> : !rows.length ?
        !adding && <div className="ready-buddy">{!message && <MealBuddy />}<div>
          <strong>Что уже есть в холодильнике?</strong>
          <p>Добавьте одно блюдо, и появится план по дням. Можно начать с <Link to="/settings#example">примера</Link>.</p>
        </div></div> : <>
          <EatingWeek key={today} items={items} today={today} />
          <h3>Готовые блюда и порции</h3>
          <p>Общий план семьи. Отмечайте только то, что уже съели. По календарю ничего не списывается.</p>
          {items.map(item=><PortionRow key={item.row.id + ':' + item.row.version} item={item}
            today={today} groupId={groupId} onDone={done} reload={reload} />)}
        </>}
  </section>
}
