import test from 'node:test'
import assert from 'node:assert/strict'
import { dailyMeals, pantrySummary } from '../src/lib/today.js'
import { cookingPlan, calendarDays } from '../src/lib/calendarDays.js'

test('Готовое блюдо не дублируется в меню готовки и не увеличивает счётчик дня', () => {
  const day = '2026-12-29'
  const cooked = {id:1, planned_at:day+'T09:00', cooked:true}
  const rows = [cooked, {...cooked,id:2,prepared_only:true}]
  assert.deepEqual(dailyMeals(rows,day), [cooked])
  assert.equal(calendarDays(day,day,cookingPlan(rows))[0].count,1)
})

test('Сегодня: местная дата семьи, по времени и без отменённых блюд', () => {
  const dates = ['2027-01-02T18:00', '2027-01-02T00:15', '2027-01-03T00:00', '2027-01-02T11:00']
  const data = dates.map((planned_at, id) => ({ id, planned_at, cancelled: id === 3, cooked: id === 1 }))
  assert.deepEqual(dailyMeals(data, '2027-01-02').map(row => row.id), [1, 0])
})

test('Сегодня: показываем неизвестные сроки и сверку, объединяем партии, исключаем закрытые', () => {
  const rows = [
    { id: 1, name: 'Хлеб', best_before: null },
    { id: 2, name: 'Рис', best_before: '2099-01-01', needs_review: true },
    { id: 3, name: 'Молоко', best_before: '2010-01-01', quantity: 10 },
    { id: 4, name: 'Молоко', best_before: '2010-01-01', quantity: 20 },
    { id: 5, name: 'Сыр', best_before: '2099-01-01' },
    { id: 6, name: 'Сыр', best_before: null, is_over: true },
    { id: 7, name: 'Масло', best_before: null, is_deleted: true },
  ]
  const result = pantrySummary(rows)
  assert.equal(result.total, 4)
  assert.deepEqual(result.alerts.map(row => row.id), [3, 2, 1])
  assert.equal(result.alerts[0].remaining, 30)
})
