import { purchaseDraft } from './mealNeeds.js'
import { planSupply } from './planSupply.js'
import { productCategories } from './receiptCategories.js'

const key = name => name.trim().replace(/\s+/g,' ').toLowerCase()

export function menuPurchases(needs, reviews, today, projection, current) {
  const listed = new Set(current.flatMap(item =>
    [key(item.name), ...(item.meal_source ? [key(item.meal_source.ingredient)] : [])]))
  return needs.flatMap(group => {
    if (group.incompatible || !(group.total > 0)) return []
    const review = reviews.find(row => row.unit === group.unit && key(row.name) === group.key)
    const result = planSupply(group,review,today,projection)
    const amount = result.missing ?? group.total
    if (!(amount > 0)) return []
    return [{...purchaseDraft(group,amount), id:group.id, listed:listed.has(group.key),
      unchecked:result.missing == null}]
  })
}

export async function addMenuPurchases(items, units, purchaseId, add, activeId) {
  const requests = items.filter(item=>!item.listed).map(item=>{
    const unit = units.find(row=>row.name===item.unit)
    if (!unit) throw new Error('Проверьте единицы измерения.')
    return {name:item.name, category:productCategories(item.name)[0] || 'По рецепту', unit_id:unit.id,
      quantity:Number(item.quantity), meal_source:item.source}
  })
  for (const [i,body] of requests.entries()) {
    if (i && !purchaseId) {
      purchaseId = await activeId()
      if (!purchaseId) throw new Error('Список изменился.')
    }
    await add({...body,purchase_id:purchaseId})
  }
  return requests.length
}
