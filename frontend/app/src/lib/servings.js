import { shiftDay } from './calendarDays.js'
import { toDisplayDate } from './pantry.js'

export const slots = ['Завтрак', 'Обед', 'Ужин', 'Перекус', 'Любое время']

export function familyDay(now = new Date()) {
  return new Intl.DateTimeFormat('sv-SE', { timeZone: 'Europe/Moscow' }).format(now)
}

export function portionsText(count, grams) {
  return grams != null ? grams + ' г' : count + ' порц.'
}

// Неполная порция идёт последней. Не планируем ещё одну порцию сразу после еды.
export function project(row, today) {
  const { remaining, remaining_g, serving_g, best_before, daily = 1 } = row
  const eaten = row.today === today ? row.eaten_today || 0 : 0
  const result = { row, days: [], warning: '', priority: 5, eaten }
  if (remaining === 0) return result
  if (!best_before || remaining == null) {
    return { ...result, warning: 'Уточните остаток и срок годности.', priority: 1 }
  }
  if (best_before < today) {
    return { ...result, warning: 'Срок истёк ' + toDisplayDate(best_before) + '. Не употребляйте блюдо.', priority: 0 }
  }
  let left = remaining
  let grams = remaining_g
  for (let i = 0; left > 0 && i <= remaining; i++) {
    const day = shiftDay(today, i)
    if (!day || day > best_before) break
    const count = Math.min(left, i ? daily : Math.max(0, daily - eaten))
    if (!count) continue
    const weight = grams == null ? null : Math.min(grams, count * serving_g)
    result.days.push({ day, count, grams: weight })
    if (grams != null) grams -= weight
    left -= count
  }
  const elapsed = row.start_day ? Math.max(0, (Date.parse(today) - Date.parse(row.start_day)) / 86400000) : 0
  if (left) {
    result.priority = 2
    result.warning = 'До ' + toDisplayDate(best_before) + ' по плану не успеете съесть ' +
      portionsText(left, grams) + '. Сверьте остаток и план.'
  } else if (best_before === today || best_before === shiftDay(today, 1)) {
    result.priority = 3
    result.warning = best_before === today ? 'Срок истекает сегодня.' : 'Срок истекает завтра.'
  } else if (remaining > Math.max(0, row.initial - elapsed * daily)) {
    result.priority = 4
    result.warning = 'Осталось больше, чем планировали. Проверьте, всё ли отметили.'
  }
  return result
}

export function agenda(rows, today) {
  return rows.map(r => project(r, today)).sort((a, b) =>
    a.priority - b.priority || (a.row.best_before || '').localeCompare(b.row.best_before || ''))
}

export function servingInput(values) {
  const fields = { slot: values.get('slot'), best_before: values.get('best_before'),
    daily: Number(values.get('daily')) }
  if (values.get('total_g') || values.get('serving_g')) {
    const total = Number(values.get('total_g'))
    const single = Number(values.get('serving_g'))
    if (!single || !total || Math.ceil(total / single) > 1000) {
      throw new Error('Укажите оба веса. Максимум 1 000 порций.')
    }
    return { ...fields, total_g: total, serving_g: single }
  }
  return fields
}
