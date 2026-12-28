const scales = { 'г':['г',1], 'кг':['г',1000], 'мл':['мл',1], 'л':['мл',1000], 'шт':['шт',1] }

export function mealNeeds(rows) {
  const groups = new Map()
  const dimensions = new Map()
  const incomplete = []
  for (const meal of rows) {
    if (meal.cancelled) continue
    if (!meal.ingredients?.length) incomplete.push(meal.name)
    meal.ingredients?.forEach((item, n) => {
      const [unit, factor] = scales[item.unit]
      const name = item.name.trim().replace(/\s+/g, ' ')
      const key = name.toLocaleLowerCase('ru-RU')
      const id = JSON.stringify([key, unit])
      if (!dimensions.has(key)) dimensions.set(key, new Set())
      dimensions.get(key).add(unit)
      if (!groups.has(id)) groups.set(id, {id, key, name, unit, total:0, parts:[]})
      const group = groups.get(id)
      const amount = meal.amounts[n] == null ? null : meal.amounts[n] * factor
      group.parts.push({meal:meal.name, date:meal.planned_at.slice(0,10), amount})
      if (amount == null || group.total == null) group.total = null
      else group.total += amount
    })
  }
  return {incomplete, needs:[...groups.values()].map(g => ({
    ...g, incompatible:dimensions.get(g.key).size > 1,
  }))}
}
