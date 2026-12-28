export const packageKinds = {
  pack: 'Упаковка', bottle: 'Бутылка', carton: 'Картонная пачка', bag: 'Пакет',
  jar: 'Банка', box: 'Коробка', tray: 'Лоток', can: 'Жестяная банка',
}

export function packageLabel(pack) {
  if (!pack) return ''
  return (packageKinds[pack.kind] ?? 'Упаковка') + ': ' + pack.count + ' × ' + pack.size + ' ' + pack.unit
}

export function packageUnits(unit) {
  if (['кг', 'г'].includes(unit)) return ['г', 'кг']
  if (['л', 'мл'].includes(unit)) return ['мл', 'л']
  return [unit]
}

export function packageTotal(pack, target = pack.unit) {
  const size = Number(String(pack.size).replace(',', '.'))
  const count = Number(pack.count)
  if (!Number.isInteger(count) || count < 1 || count > 100000 ||
      !Number.isFinite(size) || size <= 0 || size > 999999999) return ''
  if (pack.unit === 'шт' && !Number.isInteger(size)) return ''
  if (!packageUnits(target).includes(pack.unit)) return ''
  const factor = (unit) => ['кг', 'л'].includes(unit) ? 1000 : 1
  return String(Number((size * count * factor(pack.unit) / factor(target)).toPrecision(15)))
}

export function packagePayload(pack) {
  return pack ? { ...pack, count: Number(pack.count), size: String(pack.size).replace(',', '.') } : null
}

export function receiptPackage(amount) {
  if (!amount) return null
  return { kind: 'pack', count: String(amount.count), unit: amount.base_unit,
    size: String(Number((amount.quantity / amount.count).toPrecision(15))) }
}
export function suggestPackages(needed, pack, target, reserve = 0) {
  const extra = Number(String(reserve).replace(',', '.'))
  if (!pack || !Number.isFinite(needed) || needed <= 0 || !Number.isFinite(extra) ||
      extra < 0 || (target === 'шт' && !Number.isInteger(extra))) return null
  const size = Number(packageTotal({...pack, count:1}, target))
  if (!size) return null
  const count = Math.ceil(Number(((needed + extra) / size).toPrecision(15)))
  if (count < 1 || count > 100000) return null
  const total = Number(packageTotal({...pack, count}, target))
  const surplus = Number((total - needed).toFixed(9))
  return {count, total, reserve:extra, surplus, rounding:Number((surplus - extra).toFixed(9))}
}
export function packageShare(pack, target, percent, available) {
  const ratio = Number(String(percent).replace(',', '.'))
  if (!pack || !Number.isFinite(ratio) || ratio <= 0 || ratio > 100) return null
  const one = Number(packageTotal({...pack, count:1}, target))
  const amount = Number((one * ratio / 100).toPrecision(14))
  if (amount <= 0 || amount > available || (target === 'шт' && !Number.isInteger(amount))) return null
  return amount
}
