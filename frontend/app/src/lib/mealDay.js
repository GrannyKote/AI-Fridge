import { slots } from './servings.js'

const labels = new Map([
  ['Завтрак', 'Утро'], ['Обед', 'День'], ['Ужин', 'Вечер'],
  ['Перекус', 'Перекус'], ['Любое время', 'Без времени'],
])

// Используем уже распределённые порции, а не вес всей кастрюли.
export function dayPlan(entries, day, byTime = true) {
  const selected = entries.filter(e => e.day === day)
  const ids = new Set()
  let count = 0, grams = 0, unweighed = 0
  const groups = new Map()
  for (const part of selected) {
    ids.add(part.row.id)
    count += part.count
    if (part.grams == null) unweighed += part.count
    else grams += part.grams
    const key = byTime ? (labels.has(part.slot) ? part.slot : 'Любое время') : 'Блюда'
    if (!groups.has(key)) groups.set(key, new Map())
    const dishes = groups.get(key)
    if (!dishes.has(part.row.id)) dishes.set(part.row.id, {row:part.row, parts:[], count:0, grams:0})
    const dish = dishes.get(part.row.id)
    dish.parts.push(part)
    dish.count += part.count
    dish.grams = part.grams == null || dish.grams == null ? null : dish.grams + part.grams
  }
  return { dishes:ids.size, count, grams, unweighed,
    groups:(byTime ? slots : ['Блюда']).filter(k=>groups.has(k)).map(k=>({
      label:labels.get(k) || k, dishes:[...groups.get(k).values()],
    })) }
}

// Не приписываем человеку общую еду или отходы всей семьи.
export function dayMarks(activity, member = null) {
  const rows = activity.map(row=>({
    id:row.id, name:row.name,
    eaten:member == null ? row.eaten_today || 0 : row.eaten_by_today?.[member] || 0,
    discarded:member == null ? row.discarded_today || 0 : 0,
  })).filter(r=>r.eaten || r.discarded)
  return { rows, eaten:rows.reduce((n,r)=>n+r.eaten,0), discarded:rows.reduce((n,r)=>n+r.discarded,0) }
}
