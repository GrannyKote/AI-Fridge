// Добавленная вручную готовая еда не является заданием приготовить блюдо.
export function cookingPlan(rows) {
  return rows.filter(row => !row.prepared_only)
}

// Calendar dates are not instants. UTC arithmetic avoids DST and timezone shifts.
export function shiftDay(date, offset) {
  const time = new Date(date + 'T00:00:00Z')
  time.setUTCDate(time.getUTCDate() + offset)
  if (!Number.isFinite(time.getTime()) || time.getUTCFullYear() < 1 || time.getUTCFullYear() > 9999) return ''
  return time.toISOString().slice(0,10)
}

export function calendarDays(start, end, rows) {
  const counts = new Map()
  for (const row of rows || []) {
    if (row.cancelled) continue
    const date = row.planned_at.slice(0,10)
    counts.set(date, (counts.get(date) || 0) + 1)
  }
  const days = []
  for (let date = start; date && date <= end && days.length < 366; date = shiftDay(date, 1)) {
    days.push({date, count:counts.get(date) || 0})
  }
  return days
}

export function selectedMeals(rows, date) {
  return date ? rows?.filter(row => row.planned_at.slice(0,10) === date) : rows
}
