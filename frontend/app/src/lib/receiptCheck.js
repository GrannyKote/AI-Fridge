// Цена уже относится ко всей позиции. Не умножаем её на количество и не
// округляем неполные или испорченные OCR-значения до ближайшей копейки.
function kopecks(value) {
  if (typeof value !== 'number' && typeof value !== 'string') return null
  const parts = /^(\d{1,16})(?:[.,](\d{1,2}))?$/u.exec(String(value).trim())
  return parts ? BigInt(parts[1] + (parts[2] || '').padEnd(2, '0')) : null
}

function rubles(amount) {
  return (amount / 100n).toLocaleString('ru-RU') + ',' + String(amount % 100n).padStart(2, '0') + ' ₽'
}

function sum(prices) {
  let total = 0n
  for (const price of prices) {
    const amount = kopecks(price)
    if (amount === null) return null
    total += amount
  }
  return total
}

function compare(amount, total, label) {
  if (total === null) return ''
  if (amount === total) return ' Сумма совпадает с итогом ' + label + '.'
  const delta = amount > total ? amount - total : total - amount
  return ' Это на ' + rubles(delta) + (amount > total ? ' больше' : ' меньше') + ' итога ' + label + '.'
}

// Снимок цен из чека не меняется при правке, добавлении или исключении строк.
// QR и бумажный итог независимы. Их расхождение не блокирует ручную проверку.
export function receiptCheck(papers, qr, selected) {
  const messages = []
  let printed = null
  if (papers.length) {
    const totals = new Set(papers.map(paper => kopecks(paper.total)).filter(value => value !== null))
    if (totals.size === 1) {
      printed = [...totals][0]
      messages.push('ИТОГО по чеку: ' + rubles(printed) + '.')
    } else {
      messages.push(totals.size > 1 ? 'На снимках разные итоги. Сверьте чек вручную.'
        : 'Не удалось однозначно прочитать ИТОГО. Сверьте чек вручную.')
    }
    const recognized = sum(papers.flatMap(paper => paper.prices))
    messages.push(recognized === null ? 'Для сверки распознанных строк не хватает цен.'
      : 'Распознано до правок: ' + rubles(recognized) + '.' + compare(recognized, printed, 'чека'))
    if (printed !== null && recognized !== null && recognized !== printed)
      messages.push('Проверьте пропущенные строки, повторы и скидки.')
  }

  if (!papers.length && !qr) return messages
  const fiscal = kopecks(qr?.total)
  if (fiscal !== null && printed !== null && fiscal !== printed)
    messages.push('Итоги на бумаге и в QR расходятся. Проверьте, что это один чек.')
  if (!selected.length) {
    if (papers.length) messages.push('Товары не отмечены.')
    return messages
  }
  const current = sum(selected.map(line => line.price))
  if (current === null) {
    messages.push('Для сверки отмеченных товаров нужны все цены с точностью до копейки.')
  } else {
    messages.push('Отмечено с учётом правок: ' + rubles(current) + '.' +
      compare(current, printed, 'чека') + compare(current, fiscal, 'QR'))
  }
  return messages
}
