const rub = new Intl.NumberFormat('ru-RU', {
  style: 'currency', currency: 'RUB', minimumFractionDigits: 0, maximumFractionDigits: 2,
})

export const formatLimit = kopecks => rub.format(kopecks / 100)

export function parseLimit(raw) {
  const match = /^(\d{1,9})(?:[,.](\d{1,2}))?$/.exec(raw.trim())
  if (!match) return null
  return Number(match[1]) * 100 + Number((match[2] || '').padEnd(2, '0')) || null
}

export function budgetProgress(limit, spent, incomplete) {
  if (!limit || !Number.isFinite(spent) || spent < 0) return null
  const used = Math.round(spent * 100)
  const over = used > limit
  const difference = formatLimit(Math.abs(limit - used))
  const label = over
    ? (incomplete ? 'Превышение не менее ' : 'Превышение на ') + difference
    : incomplete ? 'Часть цен неизвестна. Точный остаток не рассчитан.'
    : used === limit ? 'Лимит исчерпан' : 'Осталось ' + difference
  return {fraction: Math.min(1, used / limit), over, label}
}
