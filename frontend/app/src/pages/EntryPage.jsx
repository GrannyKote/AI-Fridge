import { useEffect, useLayoutEffect } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { AuthLayout } from '../components/AuthLayout.jsx'
import { PilotDocumentsLink } from '../components/PilotDocumentsLink.jsx'
import { LogoMark } from '../components/icons.jsx'
import { MealBuddy } from '../components/MealBuddy.jsx'
import { MealExample } from '../components/MealExample.jsx'
import { entries, entryVariant, trackEntry } from '../lib/entryExperiment.js'
import { servingGrams, totalGrams } from '../lib/mealExample.js'
import '../styles/entry.css'

function Experiment({ variant }) {
  const copy = entries[variant]
  useEffect(() => { trackEntry(variant,'view') }, [variant])
  return <AuthLayout title={copy.title} subtitle={copy.subtitle}>
    <article className="entry-example">
      <strong>ПродуктыДома</strong>
      <p>{copy.example}</p>
      <small>Количество можно исправить до подтверждения.</small>
    </article>
    <Link className="btn btn--primary" to={'/register?variant='+variant}
      onClick={() => trackEntry(variant,'start')}>{copy.action}</Link>
    <Link className="btn btn--ghost" to="/login">Уже есть аккаунт? Войти</Link>
  </AuthLayout>
}

function Breakfast() {
  return <section className="entry-start__preview" aria-labelledby="breakfast-title">
    <MealBuddy level={2} flower />
    <div className="entry-start__plan">
      <h2 id="breakfast-title">Каша на три завтрака <span>{totalGrams} г</span></h2>
      <ol>
        {['Сегодня', 'Завтра', 'Послезавтра'].map(day =>
          <li key={day}>{day} <strong>{servingGrams} г</strong></li>)}
      </ol>
      <p>Пример плана, если позволяет срок годности</p>
    </div>
  </section>
}

function Benefits() {
  return <ul className="entry-start__benefits">
    <li>
      <svg aria-hidden="true" viewBox="0 0 40 40">
        <path d="M4 15h32M7 16c2 19 24 19 26 0M14 32h12M14 10c3-5-3-5 0-9M21 10c3-5-3-5 0-9M28 10c3-5-3-5 0-9" />
      </svg>
      <div><h2>Меню из запасов</h2>Подберите блюда из того, что есть в холодильнике.</div>
    </li>
    <li>
      <svg aria-hidden="true" viewBox="0 0 40 40">
        <rect x="7" y="5" width="26" height="31" rx="5" />
        <path d="m12 15 2 2 4-5m4 3h6m-16 10 2 2 4-5m4 3h6" />
      </svg>
      <div><h2>Общий список</h2>Соберите покупки вместе и не берите одно и то же.</div>
    </li>
    <li>
      <svg aria-hidden="true" viewBox="0 0 40 40">
        <path d="M7 27c3-4 3-7 3-12a10 10 0 0 1 20 0c0 5 0 8 3 12zM16 32q4 7 8 0M20 2v3M3 13q0-5 4-8M37 13q0-5-4-8" />
      </svg>
      <div><h2>Сроки под контролем</h2>Узнайте, у каких блюд скоро истекает срок.</div>
    </li>
  </ul>
}

export function EntryPage() {
  const { pathname, search } = useLocation()
  const variant = pathname === '/start' && entryVariant(search)
  useLayoutEffect(() => {
    if (variant) return
    const previous = document.title
    document.title = 'ПродуктыДома · Меню и покупки для семьи'
    return () => { document.title = previous }
  }, [variant])
  if (variant) return <Experiment variant={variant} />
  return <main className="entry-start">
    <header className="entry-start__header">
      <strong><LogoMark />ПродуктыДома</strong>
      <Link to="/login" state={{ fromStart:true }}>Войти</Link>
    </header>
    <div className="entry-start__hero">
      <div>
        <h1>Если планировать, <br />то с <span>Продукты<wbr />Дома</span></h1>
        <p className="entry-start__intro">Планируйте меню из того, что уже есть дома. Покупайте только недостающее и следите за сроками вместе с семьёй.</p>
        <div className="entry-start__actions">
          <MealExample guest />
          <span id="guest-example-hint">Для примера не нужна регистрация</span>
          <Link to="/register" state={{ fromStart:true }}>Создать аккаунт</Link>
        </div>
      </div>
      <Breakfast />
    </div>
    <Benefits />
    <PilotDocumentsLink />
  </main>
}
