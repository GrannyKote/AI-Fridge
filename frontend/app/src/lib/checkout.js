import { packagePayload, packageTotal } from './packages.js'
import { formatNumber, toIsoDate } from './pantry.js'

const number = value => Number(String(value).replace(',', '.'))

export function needsChoice(row) {
  return Number.isFinite(row.planQuantity) && row.planQuantity !== row.needed
}

export function planDifference(row) {
  const delta = row.planQuantity - row.needed
  const amount = value => formatNumber(value) + ' ' + row.unit
  return 'В списке ' + amount(row.needed) + ' · по плану ' + amount(row.planQuantity) +
    ' · разница ' + (delta > 0 ? '+' : '') + amount(delta)
}

export function targetOf(row) {
  return row.choice === 'plan' ? row.planQuantity : row.needed
}

export function chooseTarget(row, choice) {
  if (choice === 'plan' && !row.planQuantity) return {checked:false, choice:null, errors:{}}
  // Факт из чека, ручную правку и содержимое упаковки не заменяем подсказкой.
  const keepFact = row.factEdited || row.pack
  return {
    choice,
    quantity: keepFact ? row.quantity : String(targetOf({...row, choice})),
    errors: {...row.errors, choice:'', quantity:keepFact ? row.errors.quantity : ''},
  }
}

export function checkoutErrors(row) {
  const errors = {}
  if (!row.checked) return errors
  if (needsChoice(row) && !row.choice) errors.choice = 'Выберите количество по списку или по плану'
  const quantity = number(row.quantity)
  if (row.pack && (!packageTotal(row.pack, row.unit) || number(packageTotal(row.pack, row.unit)) !== quantity)) {
    errors.quantity = 'Проверьте фасовку'
  } else if (!Number.isFinite(quantity) || quantity <= 0) {
    errors.quantity = 'Введите количество больше нуля'
  }
  if (!row.unknownExpiry && !toIsoDate(row.bestBefore)) errors.bestBefore = 'Укажите срок или отметьте «Не знаю срок»'
  if (!row.placeId) errors.placeId = 'Выберите место хранения'
  if (row.price.trim() && !(Number.isFinite(number(row.price)) && number(row.price) >= 0))
    errors.price = 'Введите цену не меньше нуля'
  return errors
}

export function checkoutItem(row) {
  return {
    id:row.id, extra:row.extra, replacement_id:row.replacement?.id || null, unplanned:!!row.unplanned,
    plan_quantity:row.choice === 'plan' ? row.planQuantity : undefined,
    quantity:row.pack ? null : number(row.quantity),
    brand:row.brand?.trim() || null, package:packagePayload(row.pack),
    price:row.price.trim() ? number(row.price) : null,
    best_before:row.unknownExpiry ? null : row.bestBefore,
    storage_place_id:Number(row.placeId),
  }
}
