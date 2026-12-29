import { useLayoutEffect, useReducer, useRef } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { dateAfterDays } from '../lib/pantry.js'
import { mealExample, newExample, servingGrams, totalGrams } from '../lib/mealExample.js'
import { MealBuddy } from './MealBuddy.jsx'
import '../styles/mealExample.css'

const steps = ['add', 'check', 'cook', 'eat', 'done']
const titles = {
  add: 'Три завтрака за одну готовку',
  check: 'Хватит ли запасов?',
  cook: 'Готовим овсяную кашу',
  eat: 'По порции в день',
  done: 'Вся каша съедена!',
}
const encouragement = [
  'Начните с первого завтрака. В примере дни сменяются после каждого нажатия.',
  'Одна порция съедена. Наступил второй день, а завтрак уже готов.',
  'Третий день. Осталась ровно одна порция.',
]
const shortDate = iso => iso.slice(5).split('-').reverse().join('.')

function Recipe({ state, dispatch }) {
  const add = state.stage === 'add'
  return <>
    <p>{add ? 'Попробуйте добавить овсяную кашу в меню на три дня.' :
      'Каша в меню. Сравните рецепт с запасами в учебной кладовой.'}</p>
    <section className="meal-example__recipe" aria-label="Состав блюда">
      <strong>Овсяная каша</strong>
      <span>{totalGrams} г · 3 порции по {servingGrams} г</span>
      {state.stock.map(item => <div key={item.name} className="meal-example__row">
        <span>{item.name}</span>
        <b>{item.needed} {item.unit}</b>
      </div>)}
    </section>
    <button className="btn btn--primary" onClick={() => dispatch({ type: state.stage })}>
      {add ? 'Добавить в меню' : 'Сверить'}
    </button>
  </>
}

function Cook({ state, dispatch }) {
  const end = state.days.at(-1)
  const input = useRef(null)
  function submit(event) {
    event.preventDefault()
    dispatch({ type: 'cook' })
    input.current.focus()
  }
  return <form className="meal-example__stack" noValidate onSubmit={submit}>
    <section className="meal-example__recipe" aria-label="Результат сверки">
      <strong>Всё есть, докупать не нужно</strong>
      {state.stock.map(item => <div key={item.name} className="meal-example__row">
        <span>{item.name}</span><b>{item.needed} из {item.available} {item.unit}</b>
      </div>)}
    </section>
    <p>Получилось {totalGrams} г каши. Разделим на 3 порции по {servingGrams} г.</p>
    <label className="field">Годен до
      <input ref={input} className="field__input" type="date" required min={end} value={state.bestBefore}
        aria-invalid={Boolean(state.error)} aria-describedby="example-expiry"
        onChange={event => dispatch({ type:'expiry', date:event.target.value })} />
    </label>
    {state.error && <p role="alert">{state.error}</p>}
    <button type="button" className="btn btn--ghost" onClick={() => dispatch({ type:'expiry', date:end })}>
      Учебная дата: {shortDate(end)}
    </button>
    <p className="meal-example__note" id="example-expiry">Дата обязательна. В примере она условная, не используйте её как срок хранения домашней еды.</p>
    <button className="btn btn--primary" type="submit">Приготовить</button>
  </form>
}

function Servings({ state, dispatch }) {
  const done = state.stage === 'done'
  return <>
    <p role="status">{done ? 'Отлично! Одна готовка, три завтрака и ни одной забытой порции.' : encouragement[state.eaten]}</p>
    <section className="meal-example__recipe" aria-label="Остаток каши">
      <div className="meal-example__row">
        <strong>Осталось {state.remaining} г</strong><span>из {totalGrams} г</span>
      </div>
      <div className="meal-example__portions" aria-hidden="true">
        {state.days.map((day, i) => <span key={day} data-eaten={i < state.eaten} />)}
      </div>
      <span>Каша · до {shortDate(state.bestBefore)}</span>
    </section>
    <ol className="meal-example__days" aria-label="Завтраки на три дня">
      {state.days.map((day, i) => <li key={day} className="meal-example__row" aria-current={i === state.eaten ? 'step' : undefined}>
        <span><b>День {i+1}</b> · {shortDate(day)}<br />{servingGrams} г</span>
        {i === state.eaten ? <button className="btn btn--primary"
          aria-label={'Съедено 200 г, день ' + (i+1)}
          onClick={() => dispatch({ type:'eat', day })}>Съедено</button>
          : <span>{i < state.eaten ? 'Съедено' : 'В плане'}</span>}
      </li>)}
    </ol>
    {done ? <>
      <p className="meal-example__note">Ваша кладовая не изменилась. Можно начать со своего блюда в пустой форме.</p>
      <Link className="btn btn--primary" to="/menu?ready=1&add=1" replace>Добавить своё блюдо</Link>
    </> : <p className="meal-example__note">После готовки в учебной кладовой: {state.stock.map(item =>
      item.name.toLowerCase() + ' ' + item.available + ' ' + item.unit).join(', ')}.</p>}
  </>
}

function ExampleDialog({ onExit }) {
  const modal = useRef(null)
  const heading = useRef(null)
  const [state, dispatch] = useReducer(mealExample, null, () => newExample(dateAfterDays()))
  const { stage, eaten } = state
  const done = stage === 'done'
  const step = steps.indexOf(stage) + 1
  useLayoutEffect(() => {
    const element = modal.current
    element.showModal()
    return () => element.close()
  }, [])
  useLayoutEffect(() => {
    heading.current.focus({ preventScroll: true })
    modal.current.scrollTop = 0
  }, [stage, eaten])
  return <dialog className="meal-example" ref={modal} aria-labelledby="example-title" aria-describedby="example-note"
    onCancel={event => { event.preventDefault(); onExit() }}>
    <div className="meal-example__stack">
      <div className="meal-example__row">
        <span>Пример · {step} из {steps.length}</span>
        <button className="btn btn--link" onClick={onExit}>{done ? 'Завершить' : 'Пропустить'}</button>
      </div>
      <progress max={steps.length} value={step} aria-label="Ход примера" />
      <div className="meal-example__head">
        <MealBuddy key={done ? 'finished' : 'playing'} />
        <h2 ref={heading} tabIndex={-1} id="example-title">{titles[stage]}</h2>
      </div>
      {(stage === 'add' || stage === 'check') && <Recipe state={state} dispatch={dispatch} />}
      {stage === 'cook' && <Cook state={state} dispatch={dispatch} />}
      {(stage === 'eat' || done) && <Servings state={state} dispatch={dispatch} />}
      <div className="meal-example__row meal-example__foot">
        <span id="example-note">Учебный режим. Ничего не сохраняется.</span>
        <button className="btn btn--link" onClick={() => dispatch({ type:'reset' })}>{done ? 'Повторить' : 'Сбросить'}</button>
      </div>
    </div>
  </dialog>
}

export function MealExample() {
  const { hash, pathname, search } = useLocation()
  const navigate = useNavigate()
  const trigger = useRef(null)
  function change(open) {
    navigate({ pathname, search, hash:open ? '#example' : '' }, { replace:true, preventScrollReset:true })
    if (!open) trigger.current.focus()
  }
  return <>
    <button className="example-entry" type="button" ref={trigger} aria-haspopup="dialog"
      aria-label="Пример" aria-describedby="example-entry-text" onClick={() => change(true)}>
      <MealBuddy />
      <span><strong>Пример</strong><span id="example-entry-text">Как приготовить кашу на три дня</span></span>
      <svg aria-hidden="true" viewBox="0 0 24 24"><path d="m9 5 7 7-7 7" /></svg>
    </button>
    {hash === '#example' && <ExampleDialog onExit={() => change(false)} />}
  </>
}
