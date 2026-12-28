import { packageKinds, packageTotal } from './packages.js'

export function sellerDraft(items) {
  if (!items.length || items.length > 500) throw new Error('Выберите список от 1 до 500 строк')
  return {source:'delivery', operation_id:'delivery_'+crypto.randomUUID().replaceAll('-',''),
    items:items.map(({id,name,quantity,unit}) => ({
      line_id:id, name, requested:quantity, unit, status:'requested', quantity:null, package:null, price:null,
    }))}
}

export function reviewDelivery(input, rows) {
  if (input?.source !== 'delivery' || !/^delivery_[0-9a-f]{32}$/.test(input.operation_id) ||
      !Array.isArray(input.items) || !input.items.length || input.items.length > 500)
    throw new Error('Проверьте формат поставки')
  const matches = new Map(), issues = [], ids = new Set()
  for (const item of input.items) {
    if (!Number.isSafeInteger(item?.line_id) || ids.has(item.line_id)) throw new Error('Ошибка или повтор номера строки')
    ids.add(item.line_id)
    const row = rows.find(r => r.id === item.line_id)
    if (!row || row.name !== item.name || row.unit !== item.unit || row.needed !== item.requested)
      throw new Error('Список изменился или товар заменён. Сверьте поставку вручную.')
    const p = item.package
    let reason
    if (item.status !== 'delivered') reason = 'доставка не подтверждена'
    else if (!Number.isFinite(item.quantity) || item.quantity <= 0 || item.quantity > 1e9 ||
       (row.unit === 'шт' && !Number.isInteger(item.quantity))) reason = 'проверьте количество'
    else if (item.price != null && (!Number.isFinite(item.price) || item.price < 0)) reason = 'проверьте стоимость'
    else if (p != null && (!Object.hasOwn(packageKinds,p.kind) || !Number.isInteger(p.count) ||
      !Number.isFinite(p.size) || Number(packageTotal(p,row.unit)) !== item.quantity))
      reason = 'фасовка не совпадает с количеством'
    if (reason) issues.push(row.name + ': ' + reason)
    else matches.set(row.id,{quantity:String(item.quantity),price:item.price == null ? '' : String(item.price),
      pack:p ? {kind:p.kind,unit:p.unit,count:String(p.count),size:String(p.size)} : null})
  }
  for (const row of rows) if (!ids.has(row.id)) issues.push(row.name + ': нет в ответе продавца')
  return {key:input.operation_id,count:matches.size,issues,
    rows:rows.map(r=>({...r,...matches.get(r.id),checked:matches.has(r.id),errors:{}}))}
}
