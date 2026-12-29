import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { mealsApi, pantryApi, shoppingApi } from '../api/client.js'
import { MealBuddy } from '../components/MealBuddy.jsx'
import { FamilyProgress } from '../components/FamilyProgress.jsx'
import { dayEntries, portionsText } from '../lib/servings.js'
import { MealDay } from '../components/MealDay.jsx'
import { FoodVoice } from '../components/FoodVoice.jsx'
import { useReadyMeals } from '../lib/useReadyMeals.js'
import '../styles/servings.css'
import { useAuth } from '../auth/useAuth.js'
import { AppHeader } from '../components/AppHeader.jsx'
import { PantryDock } from '../components/PantryDock.jsx'
import { ArrowRightIcon, CartIcon, FridgeIcon, PlusIcon, UtensilsIcon } from '../components/icons.jsx'
import { badgeTextOf, dateAfterDays, displayProductName, formatAmount, formatShortDate, toIsoDate } from '../lib/pantry.js'
import { usePurchaseChanged } from '../lib/purchaseEvents.js'
import { dailyMeals, mealPriorities, pantrySummary } from '../lib/today.js'
import { useToast } from '../lib/useToast.js'
import '../styles/pantry.css'
import '../styles/today.css'

const loaders = {
  async menu(groupId, date) {
    return dailyMeals(await mealsApi.list(groupId, date, date), date)
  },
  async stock(groupId) {
    return pantrySummary(await pantryApi.products(groupId))
  },
  async shopping(groupId) {
    const [items, header] = await Promise.all([shoppingApi.list(groupId), shoppingApi.status(groupId)])
    const active = ['planned', 'partial'].includes(header?.status)
    return { items, date: active ? header.plan_date : null, partial: header?.status === 'partial' }
  },
}

// Каждый раздел обновляется независимо: сбой списка не должен скрывать сроки.
function TodaySection({ section, groupId, date, icon, title, path, children }) {
  const [revision, setRevision] = useState(0)
  const [data, setData] = useState(null)
  const [failed, setFailed] = useState(false)
  const reload = () => setRevision(n => n + 1)
  usePurchaseChanged(reload)

  useEffect(() => {
    let active = true
    setFailed(false)
    setData(null)
    loaders[section](groupId, date).then(value => {
      if (active) setData(value)
    }).catch(() => { if (active) setFailed(true) })
    return () => { active = false }
  }, [section, groupId, date, revision])

  return (
    <section className={`today-block today-block--${section}`} aria-label={title}>
      <h2><Link to={path}>{icon}{title}<ArrowRightIcon /></Link></h2>
      {failed ? <div role="alert">
        <p>Не удалось загрузить данные.</p>
        <button className="btn btn--ghost" type="button" onClick={reload}>Повторить</button>
      </div> : data === null ? <p role="status">Загрузка…</p> : children(data)}
    </section>
  )
}

function stockWarning(row) {
  const deadline = toIsoDate(row.best_before) ? badgeTextOf(row) : 'Уточнить срок'
  return row.needs_review ? deadline + ' · Сверить остаток' : deadline
}

function MealPriorities({ items, today, userId }) {
  const { first, family, review } = mealPriorities(items, today, userId)
  function renderMeal({row, portion, days, warning, priority}) {
    const next = days[0]
    const until = row.best_before
    return <li key={row.id}>
      <Link className="today-dish" to={'/menu?ready=1#prepared-' + row.id}>
        <strong>{row.name}</strong>
        {row.remaining != null && <span>Осталось {portionsText(row.remaining, row.remaining_g)}</span>}
        <ArrowRightIcon />
      </Link>
      {portion && <span className="today-serving">
        {portion.user_id ? 'Вам' : 'На семью'} · {portion.slot || row.slot} · {portionsText(portion.count, portion.grams)}
      </span>}
      {!portion && next && <span>{next.day === today ? 'Для других участников' : 'Далее ' + formatShortDate(next.day)}
        {' · '}{portionsText(next.count, next.grams)}</span>}
      {priority > 1 && <span>Годно до <time dateTime={until}>{formatShortDate(until)}</time></span>}
      {warning && <span className={'ready-risk' + (priority === 0 ? ' expired' : '')}>{warning}</span>}
    </li>
  }
  return <>
    {first.length ? <>
      <p>На сегодня, начиная с ближайшего срока годности.</p>
      <ul>{first.map(renderMeal)}</ul>
    </> : <p>На сегодня для вас нет запланированных порций.</p>}
    {!!review.length && <><h3>Проверьте перед списанием</h3><ul>{review.map(renderMeal)}</ul></>}
    {!!family.length && <><h3>Остальной план семьи</h3><ul>{family.map(renderMeal)}</ul></>}
  </>
}

export default function TodayPage() {
  const { user } = useAuth()
  const groupId = user.groups?.[0]?.id
  const [toast, setToast] = useToast()
  const [date, setDate] = useState(() => dateAfterDays())
  const { today:mealDate, items, activity = [], error, loading, reload } = useReadyMeals()

  useEffect(() => {
    const tick = () => setDate(dateAfterDays())
    const timer = window.setInterval(tick, 60_000)
    window.addEventListener('focus', tick)
    return () => { window.clearInterval(timer); window.removeEventListener('focus', tick) }
  }, [])

  return (
    <div className="pantry pantry--list">
      <div className="pantry__app">
        <AppHeader onToast={setToast} />
        <main className="content">
          <time className="today-date" dateTime={date}>
            {new Date(date + 'T00:00:00').toLocaleDateString('ru-RU',
              { weekday: 'long', day: 'numeric', month: 'long' })}
          </time>
          {!groupId ? <p role="alert">Для работы с продуктами нужна семейная группа.</p> :
            <div className="today-grid" key={groupId}>
              <FoodVoice key={mealDate} groupId={groupId} day={mealDate} userId={user.id} onToast={setToast} />
              <section className="today-block today-ready" aria-label="Что съесть первым">
                <h2><Link to="/menu?ready=1"><UtensilsIcon />Что съесть первым<ArrowRightIcon /></Link></h2>
                {error ? <p role="alert">{error} <button className="btn" onClick={reload}>Повторить</button></p> :
                  loading ? <p role="status">Загрузка…</p> : <>
                  {(!!items.length || !!activity.length) && <MealDay compact entries={dayEntries(items,null,mealDate)} day={mealDate} />}
                  {!items.length ? !activity.length && <div className="ready-buddy">
                    <MealBuddy />
                    <div><strong>Начнём с одного блюда?</strong>
                      <p>Запишите вес и срок, а я разложу порции по дням. <Link to="/settings#example">Пройти пример</Link></p>
                    </div>
                  </div> : <MealPriorities items={items} today={mealDate} userId={user.id} />}
                  <Link className="btn btn--ghost" to={items.length ? '/menu?ready=1' : '/menu?ready=1&add=1'}>
                    {items.length ? 'Календарь и отметки' : 'Добавить готовое блюдо'}</Link>
                </>}
              </section>
              <TodaySection section="menu" title="Меню на сегодня" path="/menu"
                groupId={groupId} date={date} icon={<UtensilsIcon />}>
                {rows => <>
                  {rows.length ? <ul>{rows.map(row => <li key={row.id}>
                    <time dateTime={row.planned_at}>{row.planned_at.slice(11, 16)}</time>
                    <strong>{row.name}</strong>
                    <span>{row.cooked ? 'Приготовлено' : 'Порций: ' + row.portions}</span>
                  </li>)}</ul> : <p>На сегодня готовка не запланирована. Выберите блюдо, чтобы сверить ингредиенты с запасами.</p>}
                  <Link className="btn btn--primary" to="/menu?catalog=1"><PlusIcon />Выбрать блюдо</Link>
                  <div style={{display:'flex', flexWrap:'wrap', gap:8}}>
                    <Link className="btn" to="/menu?stock=1">Из запасов</Link>
                    <Link className="btn" to="/menu?week=1">Меню на неделю</Link>
                  </div>
                </>}
              </TodaySection>
              <FamilyProgress groupId={groupId} today={mealDate} />
              <TodaySection section="stock" title="Кладовая" path="/pantry"
                groupId={groupId} date={date} icon={<FridgeIcon />}>
                {({ total, alerts }) => <>
                  {!total ? <p>Добавьте продукты, чтобы следить за сроками и остатками.</p> :
                    <p>Позиций: {total} · Требуют внимания: {alerts.length}</p>}
                  {alerts.length > 0 && <ul>{alerts.slice(0, 3).map(row => <li key={row.id}>
                    <strong>{displayProductName(row.name)}</strong>
                    <span>{stockWarning(row)}</span>
                  </li>)}</ul>}
                  <Link className="btn btn--ghost" to={alerts.length ? '/pantry' : '/pantry?add=1'}>
                    {alerts.length ? 'Проверить запасы' : 'Добавить продукт'}
                  </Link>
                </>}
              </TodaySection>
              <TodaySection section="shopping" title="Покупки" path="/shopping"
                groupId={groupId} date={date} icon={<CartIcon />}>
                {({ items, date: planned, partial }) => <>
                  <p>{planned && `На ${formatShortDate(planned)} · `}
                    {items.length ? `${partial ? 'Осталось купить' : 'Позиций'}: ${items.length}` : 'Список пуст'}</p>
                  {!!items.length && <ul>{items.slice(0, 3).map(row => <li key={row.id}>
                    <strong>{displayProductName(row.name)}</strong><span>{formatAmount(row)}</span>
                  </li>)}</ul>}
                  <Link className="btn btn--ghost" to="/shopping">{items.length ? 'Открыть список' : 'Составить список'}</Link>
                </>}
              </TodaySection>
            </div>}
        </main>
      </div>
      <PantryDock />
      <div className={`toast${toast ? ' is-visible' : ''}`} role="status">{toast}</div>
    </div>
  )
}
