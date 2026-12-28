import { CalendarIcon, CartIcon } from './icons.jsx'
import { daysUntil, daysWord } from '../lib/pantry.js'

const WEEKDAYS = [
  'Воскресенье',
  'Понедельник',
  'Вторник',
  'Среда',
  'Четверг',
  'Пятница',
  'Суббота',
]
const MONTHS = [
  'Января',
  'Февраля',
  'Марта',
  'Апреля',
  'Мая',
  'Июня',
  'Июля',
  'Августа',
  'Сентября',
  'Октября',
  'Ноября',
  'Декабря',
]

function formatPlanHeading(planDate) {
  const date = new Date(`${planDate}T00:00:00`)
  return `${WEEKDAYS[date.getDay()]}, ${date.getDate()} ${MONTHS[date.getMonth()]}`
}

function formatCountdown(planDate) {
  const days = daysUntil(planDate)

  if (days === 0) {
    return 'Сегодня'
  }
  if (days === 1) {
    return 'Завтра'
  }
  if (days > 1) {
    return `Через ${days} ${daysWord(days)}`
  }
  if (days === -1) {
    return 'Вчера'
  }

  return `${-days} ${daysWord(-days)} назад`
}

export function PlannedPurchaseBanner({ planDate, onChangeDate, onStartShopping }) {
  return (
    <section className="plan-banner" aria-label="Запланированная покупка">
      <div className="plan-card">
        <button className="plan-card__info" type="button" onClick={onChangeDate} aria-label="Изменить дату покупки">
          <span className="plan-card__icon" aria-hidden="true">
            <CalendarIcon />
          </span>
          <span className="plan-card__text">
            <span className="plan-card__date">{formatPlanHeading(planDate)}</span>
            <span className="plan-card__eta">{formatCountdown(planDate)}</span>
          </span>
        </button>

        <button className="plan-card__calc" type="button" onClick={onStartShopping}>
          <CartIcon />
          Начать покупки
        </button>
      </div>
    </section>
  )
}
