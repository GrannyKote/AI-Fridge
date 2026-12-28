const scales = { 'г':['г',1], 'кг':['г',1000], 'мл':['мл',1], 'л':['мл',1000], 'шт':['шт',1] }

export function recipeIdeas(product, recipes, days) {
  const unit = scales[product.unit]
  if (!unit || !Number.isFinite(days) || days < 0 || product.needs_review || !(product.remaining > 0)) return []
  const name = product.name.trim().toLowerCase()
  return recipes.flatMap(recipe => {
    const parts = recipe.ingredients?.filter(i => i.name.trim().toLowerCase() === name)
    if (!parts?.length || parts.some(i => !(i.amount > 0) || scales[i.unit]?.[0] !== unit[0])) return []
    const need = parts.reduce((sum,i) => sum + i.amount * scales[i.unit][1],0)
    return [{name:recipe.name, id:recipe.meal_id, need:Number((need / unit[1]).toPrecision(12)),
      portions:recipe.base_portions || recipe.portions, enough:product.remaining * unit[1] >= need}]
  }).sort((a,b) => Number(b.enough) - Number(a.enough)).slice(0,3)
}

export function mealNeeds(rows) {
  const groups = new Map()
  const dimensions = new Map()
  const incomplete = []
  for (const meal of rows) {
    if (meal.cancelled || meal.cooked) continue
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
      group.parts.push({id:meal.id, version:meal.version, meal:meal.name, date:meal.planned_at.slice(0,10), amount})
      if (amount == null || group.total == null) group.total = null
      else group.total += amount
    })
  }
  return {incomplete, needs:[...groups.values()].map(g => ({
    ...g, incompatible:dimensions.get(g.key).size > 1,
  }))}
}
export function shortage(group, review, today) {
  if (group.total == null || group.incompatible) return {reason:'Уточните состав и единицы'}
  if (!review || review.state !== 'confirmed' || review.changed)
    return {reason:'Уточните остаток'}
  if (review.amount > 0 && !review.best_before) return {reason:'Уточните срок годности'}
  const eligible = group.parts.reduce((sum, part) =>
    review.best_before >= today && review.best_before >= part.date ? sum + part.amount : sum, 0)
  const used = Math.min(review.amount, eligible)
  return {used, missing: Math.max(0, Number((group.total - used).toFixed(9)))}
}
export function purchaseDraft(group, missing) {
  return {name:group.name, quantity:String(missing), unit:group.unit,
    source:{ingredient:group.name, unit:group.unit,
      versions:Object.fromEntries(group.parts.map(p => [p.id, p.version]))}}
}
