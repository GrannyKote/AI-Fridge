import { shiftDay } from './calendarDays.js'

const moscow = new Intl.DateTimeFormat('sv-SE', { timeZone:'Europe/Moscow' })
const rubles = new Intl.NumberFormat('ru-RU', {
  style:'currency', currency:'RUB', minimumFractionDigits:0, maximumFractionDigits:2,
})

export function reportToday(now = new Date()) {
  return moscow.format(now)
}

export function reportPeriod(mode, day) {
  if (!/^\d{4}-\d\d-\d\d$/.test(day) || shiftDay(day,0) !== day) return null
  if (mode === 'week') {
    const offset = (new Date(day).getUTCDay() + 6) % 7
    const start = shiftDay(day,-offset)
    return {start, end:shiftDay(start,6), previous:shiftDay(start,-7), next:shiftDay(start,7)}
  }
  const start = day.slice(0,7) + '-01'
  const next = shiftDay(start,31).slice(0,7) + '-01'
  return {start, end:shiftDay(next,-1), previous:shiftDay(start,-1).slice(0,7) + '-01', next}
}

export function money(n) {
  return Number.isFinite(n) ? rubles.format(n) : 'Нет суммы'
}

export function reportRange(mode,day,today) {
  const period = reportPeriod(mode,day)
  if (!period || !period.end || period.start > today) return null
  return {...period, end:period.end < today ? period.end : today}
}

export function costText(metric) {
  if (!metric.priced && !metric.missing) return 'Нет записей'
  if (!Number.isFinite(metric.amount)) return 'Нет цен'
  return money(metric.amount) + (metric.missing ? ' (неполная сумма)' : '')
}

export function changeText(current,previous,delta) {
  if (current.missing || previous.missing) return 'Не все цены известны'
  if (!Number.isFinite(current.amount) || !Number.isFinite(previous.amount) || !Number.isFinite(delta))
    return 'Недостаточно данных'
  if (!delta) return 'Без изменений'
  return (delta > 0 ? 'Больше на ' : 'Меньше на ') + money(Math.abs(delta))
}

export function purchaseComparison(row) {
  const format = n => n.toLocaleString('ru-RU',{maximumFractionDigits:6}) + ' ' + row.unit
  const planned = row.unplanned ? 'Вне плана' :
    row.planned == null ? 'Нет утверждённого количества' : 'План: ' + format(row.planned)
  return planned + ' · Куплено: ' + format(row.actual)
}
