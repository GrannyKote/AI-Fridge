import { mergeMatchingProducts, statusOf, toIsoDate } from './pantry.js'
import { cookingPlan } from './calendarDays.js'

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
