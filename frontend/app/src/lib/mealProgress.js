import { money } from './insights.js'

const portions = new Intl.PluralRules('ru')
const names = {one:'порция', few:'порции', many:'порций'}

export function portionText(n) {
  return n + ' ' + names[portions.select(n)]
}

export function weightText({portions, grams, unknown_weight}) {
  if (!portions) return ''
  if (!Number.isFinite(grams)) return 'Вес неизвестен'
  const known = grams.toLocaleString('ru-RU') + ' г'
  return unknown_weight ? known + ' по известным весам · без веса: ' + portionText(unknown_weight) : known
}

export function discardedCostText(cost) {
  if (!cost?.priced || !Number.isFinite(cost.amount)) return 'Нет данных'
  const amount = money(cost.amount)
  return cost.missing ? amount + ' · неполная сумма, без оценки: ' + cost.missing + ' из ' +
    (cost.priced + cost.missing) + ' отметок' : amount
}
