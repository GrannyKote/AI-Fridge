import { mergeMatchingProducts, statusOf, toIsoDate } from './pantry.js'
import { cookingPlan } from './calendarDays.js'

// Читаем уже распределённые порции. Чужая порция и завтрашний завтрак
// не становятся рекомендацией на сегодня, даже если срок совсем близко.
export function mealPriorities(items, today, userId) {
  const first = [], family = [], review = []
  for (const item of items) {
    const { row, days } = item
    if (row.remaining === 0) continue
    if (item.priority < 2 || !row.best_before || row.best_before < today || row.remaining == null) {
      review.push(item)
      continue
    }
    const next = days[0]
    const own = next?.parts?.find(p => p.user_id === userId)
    if (next?.day === today && (!row.allocations?.length || own)) {
      first.push({ ...item, portion: own || next })
    } else {
      family.push(item)
    }
  }
  // Ближайшая дата важнее отставания от темпа у более свежего блюда.
  first.sort((a,b) => a.row.best_before.localeCompare(b.row.best_before) || a.priority - b.priority)
  return { first, family, review }
}

export function dailyMeals(rows, date) {
  return cookingPlan(rows)
    .filter(row => !row.cancelled && row.planned_at.slice(0, 10) === date)
    .sort((a, b) => a.planned_at.localeCompare(b.planned_at))
}

export function pantrySummary(rows) {
  const stock = mergeMatchingProducts(rows.filter(row => !row.is_over && !row.is_deleted))
  const alerts = stock.filter(row => row.needs_review || !toIsoDate(row.best_before) || statusOf(row) !== 'fresh')
    .sort((a, b) => (toIsoDate(a.best_before) || '9999').localeCompare(toIsoDate(b.best_before) || '9999'))
  return { total: stock.length, alerts }
}
