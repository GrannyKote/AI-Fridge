import { dishDraft } from './dishCatalog.js'
import { shiftDay } from './calendarDays.js'

export function participantKey(members) {
  return JSON.stringify(members.map(m => [m.user_id, ...['preferences','exclusions','allergens']
    .map(k => [...(m[k] || [])].sort())]).sort((a,b) => a[0]-b[0]))
}

export function plannerOptions(settings, members, favourites, picks = {}) {
  const selected = members.filter(m => settings.people.includes(m.user_id))
  if (!selected.length) throw Error('Выберите хотя бы одного участника.')
  const size = Number(settings.portions)
  if (!Number.isInteger(size) || size < 1 || size > 100)
    throw Error('Укажите целое число людей от 1 до 100.')
  if (!settings.start || !shiftDay(settings.start,6)) throw Error('Проверьте дату начала недели.')
  return {
    start:settings.start, portions:size, days:7, batchDays:Number(settings.batchDays),
    category:settings.category, minutes:Number(settings.minutes) || undefined,
    difficulty:settings.difficulty, exclude:settings.exclude, avoid:settings.avoid,
    members:selected, favourites, picks, budget:settings.budget === '' ? undefined : Number(settings.budget),
    readyOnly:settings.readyOnly, expiringOnly:settings.expiringOnly,
  }
}

// The server owns templates, ingredient quantities, stock checks and purchase writes.
export function weekCommand(start, entries, action = 'preview', revision, memberIds) {
  if (!entries.length) throw Error('Нет блюд для сохранения.')
  if (!['preview','shop','save'].includes(action) || (action !== 'preview' && !revision))
    throw Error('Сначала проверьте список докупки.')
  if (memberIds && (!memberIds.length || !memberIds.every(id => Number.isInteger(id) && id > 0)))
    throw Error('Проверьте участников меню.')
  return {start,action, ...(action !== 'preview' ? {revision} : {}),
    ...(memberIds ? {member_ids:[...memberIds]} : {}),
    entries:entries.map(({dish,portions,date,days}) => ({
      template_id:dish.id, portions, days, planned_at:dishDraft(dish,portions,date).planned_at,
    }))}
}

export function weekPrice(cost, budget) {
  if (!Number.isFinite(cost)) return 'Данных о ценах недостаточно'
  const money = value => value.toLocaleString('ru-RU',{maximumFractionDigits:2}) + ' ₽'
  if (!Number.isFinite(budget)) return 'Докупка: около ' + money(cost)
  return 'Около ' + money(cost) + ' из ' + money(budget) +
    (cost > budget ? ' · превышение на ' + money(cost-budget) : '')
}
