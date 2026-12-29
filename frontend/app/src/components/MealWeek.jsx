import { calendarDays, shiftDay } from '../lib/calendarDays.js'
import '../styles/mealWeek.css'

const weekday = new Intl.DateTimeFormat('ru-RU', { weekday:'short', timeZone:'UTC' })
const fullDate = new Intl.DateTimeFormat('ru-RU', { dateStyle:'full', timeZone:'UTC' })

export function MealWeek({start, end, today, selected, rows, onSelect, onRange}) {
  const days = calendarDays(start,end,rows)
  const previous = shiftDay(start,-7)
  const next = shiftDay(start,7)
  return <section className="meal-week" aria-label="Календарь питания">
    <div className="meal-week__nav">
      <button type="button" aria-label="Предыдущая неделя" disabled={!previous}
        onClick={() => onRange(previous,shiftDay(previous,6))}>‹</button>
      <button type="button" onClick={() => onRange(today,shiftDay(today,6))}>С сегодняшнего дня</button>
      <button type="button" aria-label="Следующая неделя" disabled={!next || !shiftDay(next,6)}
        onClick={() => onRange(next,shiftDay(next,6))}>›</button>
    </div>
    <div className="meal-week__days">
      {days.map(({date,count}) => <button type="button" key={date}
        aria-label={fullDate.format(new Date(date)) + (rows ? ', блюд: ' + count : '')}
        aria-current={date === today ? 'date' : undefined} aria-pressed={date === selected}
        onClick={() => onSelect(date)}>
        {weekday.format(new Date(date))}<b>{date.slice(-2)}</b>
        <span>{rows && count ? count : '·'}</span>
      </button>)}
    </div>
    <button type="button" aria-pressed={!selected} onClick={() => onSelect('')}>Весь период</button>
    {selected && <small>На {selected.split('-').reverse().join('.')} · Сводка продуктов за весь период</small>}
  </section>
}
