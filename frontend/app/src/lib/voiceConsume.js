import { voiceProducts } from './voiceProducts.js'
import { dateAfterDays, toIsoDate } from './pantry.js'

const scale = new Map([['г',['г',1]],['кг',['г',1000]],['мл',['мл',1]],['л',['мл',1000]],['шт',['шт',1]]])
const clean = text => text.toLowerCase().trim().replaceAll('ё','е').replace(/\s+/gu,' ')
const precision = n => Number(n.toPrecision(14))

export function consumptionDraft(text, products, today = dateAfterDays()) {
  const raw = clean(text).replace(/[.!?]+$/u,'')
  const spoiled = /^(?:выбросил[аи]?|выкинул[аи]?|испорчен[оыа]?|испортил(?:ся|ось|ась|ись))\s+/u
  const used = /^(?:спиши|списать|съел[аи]?|выпил[аи]?|использовал[аи]?|израсходовал[аи]?)\s+/u
  const waste = spoiled.test(raw)
  if (!waste && !used.test(raw)) throw Error('Начните с «съели», «спиши» или «выбросили».')
  const items = voiceProducts(raw.replace(waste ? spoiled : used,''))
  if (items.length !== 1) throw Error('Укажите один продукт за раз.')
  const [{name, unit, quantity}] = items
  if (!Number.isFinite(quantity) || quantity <= 0 || !scale.has(unit))
    throw Error('Нужны название, количество и единица. Например: «Съели 100 г риса».')
  const matches = products.filter(p => !p.is_deleted && !p.is_over && clean(p.name) === clean(name))
  if (!matches.length) throw Error('Нет точного совпадения. Проверьте название в кладовой.')
  const [base, multiplier] = scale.get(unit)
  const options = matches.map(product => {
    const target = scale.get(product.unit)
    const amount = target?.[0] === base ? precision(quantity * multiplier / target[1]) : null
    const expected = precision(Number(product.remaining))
    const date = toIsoDate(product.best_before)
    let error = ''
    if (product.needs_review || !Number.isFinite(expected)) error = 'Сначала сверьте остаток'
    else if (!amount || !Number.isFinite(amount)) error = 'Единицы не совпадают'
    else if (amount > expected) error = 'Недостаточно в этой партии'
    else if (!waste && !date) error = 'Срок неизвестен. Проверьте партию'
    return {product, amount, expected, error, ...(date && date < today ? {expired:true} : {})}
  })
  return {waste, options}
}
