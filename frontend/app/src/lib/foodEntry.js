import { matchFoodName } from './foodVoice.js'
import { packageTotal, packageUnits } from './packages.js'
import { toIsoDate } from './pantry.js'

// Одна строка относится ровно к одной партии или заготовке. ID разных типов могут совпасть.
export function foodSources(products, meals) {
  const sources = []
  function add(kind, row) {
    if (row.is_deleted || row.is_over || row.remaining === 0) return
    const unit = kind === 'meal' ? 'порц.' : row.unit
    const date = toIsoDate(row.best_before) || null
    const place = kind === 'meal' ? 'Блюдо' : row.storage_place || 'Кладовая'
    sources.push({key:kind + ':' + row.id, kind, row, unit, date,
      title:[row.name, row.brand, place, row.remaining == null ? 'уточнить' : row.remaining + ' ' + unit,
        date ? 'до ' + date.split('-').reverse().join('.') : 'без срока', '№' + row.id].filter(Boolean).join(' · ')})
  }
  for (const row of meals) add('meal',row)
  for (const row of products) add('product',row)
  return sources
}

export function draftFoodLine(item, sources) {
  const unit = item.unit?.startsWith('порц') ? 'порц.' : item.unit
  const matches = sources.filter(s => matchFoodName(item.name,s.row.name) &&
    (unit !== 'порц.' || s.kind === 'meal'))
  const source = matches.length === 1 ? matches[0] : null
  return {name:item.name, key:source?.key || '', matches:matches.map(s=>s.key),
    amount:item.amount == null ? '' : String(item.amount), unit:unit || source?.unit || ''}
}

// Для блюда вес разрешён только тогда, когда он точно даёт целое число оставшихся
// порций. 525 г при 200 г на порцию: 3 порции, но не 2.625 и не округление вниз.
export function reviewFoodLine(line, source, action, memberId, day) {
  if (!source) return {error:'Выберите блюдо или партию из запасов.'}
  const {row, kind, unit, date} = source
  const expired = Boolean(date && date < day)
  const fail = error => ({error,expired})
  if (row.needs_review || row.remaining == null || !Number.isFinite(Number(row.remaining)))
    return fail('Сначала сверьте остаток.')
  if (action === 'eat' && !date) return fail('Уточните срок в карточке.')
  const raw = String(line.amount).trim().replace(',', '.')
  if (!/^\d+(?:\.\d+)?$/u.test(raw) || !(Number(raw) > 0) || !Number.isFinite(Number(raw)))
    return fail('Уточните количество.')
  const pack = {size:raw, count:1, unit:line.unit}
  if (kind === 'product') {
    if (!packageUnits(unit).includes(line.unit)) return fail('Проверьте единицу измерения.')
    const amount = Number(packageTotal(pack,unit))
    if (!amount) return fail('Уточните количество и единицу.')
    if (amount > Number(row.remaining)) return fail('В этой партии недостаточно продукта.')
    return {expired, label:amount + ' ' + unit, item:{kind,id:row.id,amount,unit,
      expected:Number(row.remaining),best_before:date}}
  }
  if (action === 'eat' && row.allocations?.length && !row.allocations.some(a=>a.user_id === memberId))
    return fail('Укажите, кто съел блюдо, из числа участников его плана.')
  let amount = Number(raw)
  if (line.unit !== 'порц.') {
    const grams = Number(packageTotal(pack,'г'))
    if (!grams || !row.serving_g || !row.remaining_g)
      return fail('Укажите целое число порций.')
    amount = grams === row.remaining_g ? row.remaining : grams / row.serving_g
    if (grams > row.remaining_g || !Number.isInteger(amount))
      return fail('Вес не совпадает с целыми порциями. Проверьте остаток.')
  }
  if (!Number.isInteger(amount) || amount > row.remaining)
    return fail('Проверьте число целых порций и остаток.')
  const weight = row.remaining_g && row.serving_g ? Math.min(row.remaining_g, amount * row.serving_g) : null
  return {expired, label:amount + ' порц.' + (weight ? ' · ' + weight + ' г' : ''),
    item:{kind,id:row.id,amount,version:row.version}}
}

export function reviewFood(lines, sources, action, memberId, day) {
  const byKey = new Map(sources.map(s=>[s.key,s]))
  return lines.map(line=>{
    const review = reviewFoodLine(line,byKey.get(line.key),action,memberId,day)
    if (line.key && lines.some(other=>other !== line && other.key === line.key))
      return {expired:review.expired,error:'Партия повторяется. Объедините количество или выберите другую.'}
    return review
  })
}
