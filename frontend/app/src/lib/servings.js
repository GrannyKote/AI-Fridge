import { shiftDay } from './calendarDays.js'
import { toDisplayDate, toIsoDate } from './pantry.js'

export const slots = ['Завтрак', 'Обед', 'Ужин', 'Перекус', 'Любое время']

export function familyDay(now = new Date()) {
  return new Intl.DateTimeFormat('sv-SE', { timeZone: 'Europe/Moscow' }).format(now)
}

export function portionsText(count, grams) {
  return grams != null ? grams + ' г' : count + ' порц.'
}

// Сначала распределяем один остаток, и только потом фильтруем календарь по человеку.
function splitDay(row, count, grams, firstDay) {
  const people = [...row.allocations].sort((a,b) =>
    slots.indexOf(a.slot) - slots.indexOf(b.slot) || a.user_id - b.user_id)
  const parts = []
  for (const person of people) {
    if (!count) break
    const used = firstDay ? row.eaten_by_today?.[person.user_id] || 0 : 0
    const take = Math.min(count, Math.max(0, person.daily - used))
    if (!take) continue
    const weight = grams == null ? null : Math.min(grams, take * row.serving_g)
    parts.push({ user_id:person.user_id, slot:person.slot, count:take, grams:weight })
    count -= take
    if (grams != null) grams -= weight
  }
  return parts
}

export function dayEntries(items, memberId = null, onlyDay = null) {
  const entries = []
  for (const {row, days} of items) {
    for (const day of days) {
      if (onlyDay && day.day !== onlyDay) continue
      if (day.parts) {
        for (const part of day.parts) {
          if (memberId == null || part.user_id === memberId) entries.push({ row, day:day.day, ...part })
        }
      } else if (memberId == null) entries.push({row, ...day, user_id:null, slot:row.slot})
    }
  }
  return entries.sort((a,b) => a.day.localeCompare(b.day) || slots.indexOf(a.slot) - slots.indexOf(b.slot))
}

export function nearDeadline(until, today) {
  return !!until && (until === today || until === shiftDay(today, 1))
}

// Неполная порция идёт последней. Не планируем ещё одну порцию сразу после еды.
export function project(row, today) {
  const { remaining, remaining_g, serving_g, best_before, daily = 1 } = row
  const eaten = row.today === today ? row.eaten_today || 0 : 0
  const result = { row, days: [], warning: '', priority: 5, eaten }
  if (remaining === 0) return result
  if (!best_before || toIsoDate(best_before) !== best_before || remaining == null) {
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
    const entry = { day, count, grams: weight }
    if (row.allocations?.length) entry.parts = splitDay(row, count, weight, !i && row.today === today)
    result.days.push(entry)
    if (grams != null) grams -= weight
    left -= count
  }
  const elapsed = row.start_day ? Math.max(0, (Date.parse(today) - Date.parse(row.start_day)) / 86400000) : 0
  if (left) {
    result.priority = 2
    result.warning = 'До ' + toDisplayDate(best_before) + ' по плану не успеете съесть ' +
      portionsText(left, grams) + '. Сверьте остаток и план.'
  } else if (nearDeadline(best_before, today)) {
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
  if (values.get('mode') === 'people') {
    if (values.get('roster_incomplete'))
      throw new Error('Обновите список участников или уберите недоступных из плана.')
    const ids = values.getAll('person').map(Number)
    if (!ids.length || new Set(ids).size !== ids.length)
      throw new Error('Выберите участников для распределения порций.')
    const allocations = ids.map(user_id => ({user_id, daily:Number(values.get('daily_' + user_id)),
      slot:values.get('slot_' + user_id)}))
    if (!allocations.every(a => Number.isSafeInteger(a.user_id) && a.user_id > 0 &&
      Number.isInteger(a.daily) && a.daily > 0 && slots.includes(a.slot)))
      throw new Error('Проверьте порции и время для каждого участника.')
    fields.allocations = allocations
    fields.daily = allocations.reduce((total,a) => total + a.daily, 0)
    if (fields.daily > 1000) throw new Error('Максимум 1 000 порций в день на семью.')
    fields.slot = allocations.every(a=>a.slot===allocations[0].slot) ? allocations[0].slot : 'Любое время'
  } else if (values.get('mode') === 'family') fields.allocations = []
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
