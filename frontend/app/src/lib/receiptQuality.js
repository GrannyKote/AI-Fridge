import { measures } from './importReview.js'
import { packageTotal } from './packages.js'

// Сравниваем исходные десятичные значения без округления и без пересчёта
// единиц. Цена относится ко всей строке, даже если товаров несколько.
function decimal(value, money = false) {
  const text = String(value ?? '').trim().replace(',', '.')
  const valid = money ? /^\d{1,16}(?:\.\d{1,2})?$/ : /^\d+(?:\.\d+)?$/
  if (!valid.test(text)) return ''
  const [whole, fraction = ''] = text.split('.')
  const tail = fraction.replace(/0+$/, '')
  return whole.replace(/^0+(?=\d)/, '') + (tail ? '.' + tail : '')
}

function uncertainName(name, line) {
  return !/\p{L}.*\p{L}/u.test(name) || /[?\uFFFD]|\p{L}\d+\p{L}/u.test(name)
    || Boolean(line.suggestedName || line.nameChoices?.length)
}

export function receiptIssues(lines) {
  const issues = lines.map(() => [])
  const first = new Map()
  lines.forEach((line, index) => {
    if (!line.receiptLine) return
    const hints = issues[index]
    const name = (line.name || '').normalize('NFC').trim().replace(/\s+/g, ' ').toLowerCase()
    const price = decimal(line.price, true)
    const quantity = decimal(line.quantity)
    const complete = quantity && measures.includes(line.unit) &&
      packageTotal({size:quantity, count:1, unit:line.unit})
    if (!price) hints.push(String(line.price ?? '').trim() ? 'Сверьте цену с чеком.' : 'Нет цены.')
    if (!complete) hints.push('Уточните количество и единицу.')
    if (uncertainName(name, line)) hints.push('Сверьте название с чеком.')

    // Пустые поля не доказывают совпадение. Отдельные партии уже подтверждены.
    if (line.distinct || !name || !price || !complete) return
    const key = JSON.stringify([name, quantity, line.unit, price])
    const previous = first.get(key)
    if (!previous) {
      first.set(key, {index, flagged:false})
      return
    }
    if (!previous.flagged) {
      issues[previous.index].push(repeatHint(index))
      previous.flagged = true
    }
    hints.push(repeatHint(previous.index))
  })
  return issues
}

function repeatHint(index) {
  return 'Возможный повтор строки ' + (index + 1) + '. Если купили два одинаковых товара, оставьте оба.'
}
