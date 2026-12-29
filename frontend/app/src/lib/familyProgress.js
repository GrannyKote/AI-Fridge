import { shiftDay } from './calendarDays.js'

const levels = [
  { threshold:0, name:'Росток' },
  { threshold:1, name:'Помощник', reward:'Косынка' },
  { threshold:3, name:'Повар', reward:'Колпак' },
  { threshold:7, name:'Шеф', reward:'Звезда' },
]

const count = n => Number.isSafeInteger(n) && n >= 0
const validDay = d => typeof d === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(d) && shiftDay(d, 0) === d

// Не выдаём пустую неделю или начальный уровень вместо неполного ответа сервера.
export function familyProgress(data, groupId) {
  const { group_id, today, week, lifetime } = data || {}
  if (!Number.isSafeInteger(groupId) || group_id !== groupId || !week || !lifetime ||
      !validDay(today) || !validDay(week.start) || !validDay(week.end) ||
      new Date(week.start).getUTCDay() !== 1 || shiftDay(week.start, 6) !== week.end ||
      today < week.start || today > week.end ||
      ![week.planned, week.completed, lifetime.cooked, lifetime.eaten].every(count) ||
      week.completed > week.planned || week.completed > lifetime.cooked) return null

  const cooked = lifetime.cooked
  const level = levels.filter(l => cooked >= l.threshold).length
  const next = levels[level] || null
  // Награда за знакомство с отметкой одна. Ни частота еды, ни объём на уровень не влияют.
  const flower = lifetime.eaten > 0
  const rewards = levels.slice(1).map(l => ({
    title:l.reward, earned:cooked >= l.threshold,
    condition:l.threshold === 1 ? 'Первая готовка' : 'Готовок: ' + l.threshold,
  }))
  rewards.push({ title:'Цветок на ложке', earned:flower, condition:'Первая отметка «Съели»' })
  const weekLabel = !week.planned ? 'На неделю нет планов готовки' :
    'План недели: готово ' + week.completed + ' из ' + week.planned
  return { week, weekLabel, completedAll:week.planned > 0 && week.completed === week.planned,
    level, name:levels[level-1].name, next, flower, rewards, cooked }
}
