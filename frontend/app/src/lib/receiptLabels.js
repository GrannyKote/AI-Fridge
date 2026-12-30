// Разметка формируется только вручную, без импорта кода распознавания.
export const labelUnits = ['шт', 'г', 'кг', 'мл', 'л']
const taskFields = ['type', 'version', 'id', 'text']
const draftFields = [...taskFields, 'entry', 'reviewer', 'total', 'items']
const itemFields = ['name', 'quantity', 'unit', 'price', 'rate']
const code = /^[A-Za-z0-9_-]{1,64}$/u

export async function receiptSource(file) {
  if (!file.size || file.size > 32 * 1024 * 1024) throw Error('Выберите непустой оригинал до 32 МиБ.')
  const bytes = new Uint8Array(await file.slice(0,12).arrayBuffer())
  const header = String.fromCharCode(...bytes)
  let type
  if (header.startsWith('%PDF-')) type = 'application/pdf'
  else if (header.startsWith('\xff\xd8\xff')) type = 'image/jpeg'
  else if (header.startsWith('\x89PNG\r\n\x1a\n')) type = 'image/png'
  else if (header.startsWith('RIFF') && header.slice(8) === 'WEBP') type = 'image/webp'
  else throw Error('Нужен файл JPEG, PNG, WebP или PDF.')
  // Не наследуем от файла произвольный MIME или имя.
  return file.slice(0,file.size,type)
}

function token() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2,'0')).join('')
}

export function emptyItem() {
  return {name:'', quantity:'', unit:'', price:'', rate:''}
}

export function newLabels() {
  return {type:'receipt-draft', version:1, entry:token(), id:token().slice(0,12),
    text:'', reviewer:'', total:'', items:[emptyItem()]}
}

function shape(value, fields) {
  return value !== null && typeof value === 'object' && !Array.isArray(value) &&
    Object.keys(value).length === fields.length && fields.every(key => Object.hasOwn(value,key))
}

function bounded(value, max) {
  return typeof value === 'string' && value.length <= max && !value.includes('\0') &&
    (max === 32000 || !/[\r\n]/u.test(value))
}

function validTask(doc) {
  return code.test(doc.id) && Boolean(doc.text.trim()) && !textProblem(doc.text)
}

function textProblem(text) {
  // Включаем разделители записей, как Python str.splitlines() в оценщике.
  const lines = text.replaceAll('\x1c','\n').replaceAll('\x1d','\n').replaceAll('\x1e','\n')
    .split(/\r\n|[\n\r\v\f\x85\u2028\u2029]/u)
  if (lines.at(-1) === '') lines.pop()
  return text.length > 32000 || lines.length > 500 || lines.some(line => line.length > 512)
}

function draftShape(doc) {
  return shape(doc,draftFields) && doc.type === 'receipt-draft' && doc.version === 1 &&
    bounded(doc.entry,32) && /^[0-9a-f]{32}$/u.test(doc.entry) && bounded(doc.id,64) &&
    bounded(doc.reviewer,64) && bounded(doc.text,32000) && bounded(doc.total,32) &&
    Array.isArray(doc.items) && doc.items.length <= 500 && doc.items.every(row =>
      shape(row,itemFields) && itemFields.every(key => bounded(row[key], key === 'name' ? 512 : 32)) &&
      (!row.unit || labelUnits.includes(row.unit)))
}

export function readLabels(json, compareOnly = false) {
  let doc
  try { doc = JSON.parse(json) } catch { throw Error('Не удалось прочитать JSON.') }
  if (!compareOnly && shape(doc,taskFields) && doc.type === 'receipt-task' && doc.version === 1 &&
      bounded(doc.id,64) && bounded(doc.text,32000) && validTask(doc)) {
    return {...newLabels(), id:doc.id, text:doc.text}
  }
  if (!draftShape(doc)) throw Error(compareOnly ? 'Для сравнения нужен черновик версии 1.'
    : 'Нужен черновик или задание версии 1. Эталон и ответы распознавания не импортируются.')
  return doc
}

export function blindTask(doc) {
  if (!draftShape(doc) || !validTask(doc)) throw Error('Проверьте код документа и текст OCR.')
  return {type:'receipt-task', version:1, id:doc.id, text:doc.text}
}

// Максимум девять цифр до точки. В расчётах только целые копейки и миллионные доли.
function scaled(raw, digits) {
  const match = /^(0|[1-9]\d{0,8})(?:[.,](\d{1,6}))?$/u.exec(raw.trim())
  if (!match || (match[2]?.length ?? 0) > digits) return null
  return BigInt(match[1] + (match[2] || '').padEnd(digits,'0'))
}

function money(cents) {
  return String(cents / 100n) + '.' + String(cents % 100n).padStart(2,'0')
}

function amount(value) {
  const fraction = String(value % 1000000n).padStart(6,'0').replace(/0+$/u,'')
  return String(value / 1000000n) + (fraction ? '.' + fraction : '')
}

function checkRow(row) {
  const quantity = scaled(row.quantity,6)
  const price = scaled(row.price,2)
  const rate = scaled(row.rate,2)
  const errors = []
  if (!row.name.trim()) errors.push('Нужно название.')
  if (!row.unit) errors.push('Выберите единицу.')
  if (!quantity) errors.push('Количество должно быть больше нуля, до 6 знаков после запятой.')
  else if (row.unit === 'шт' && quantity % 1000000n) errors.push('Штуки указывают целым числом.')
  if (price === null) errors.push('Укажите сумму строки с точностью до копейки.')
  if (row.rate.trim()) {
    if (rate === null) errors.push('Проверьте цену за единицу.')
    else if (quantity && price !== null) {
      const expected = (quantity * rate + 500000n) / 1000000n
      if (expected !== price) errors.push('По цене за единицу выходит ' + money(expected) + ' ₽. Проверьте скидку.')
    }
  }
  return {error:errors.join(' '), price, item:errors.length ? null :
    {name:row.name.trim(), quantity:amount(quantity), unit:row.unit, price:money(price)}}
}

export function inspectLabels(doc) {
  if (!draftShape(doc)) throw Error('Проверьте поля черновика.')
  const problems = []
  if (!code.test(doc.id)) problems.push('Нужен код чека: латинские буквы, цифры, дефис или подчёркивание.')
  if (!code.test(doc.reviewer)) problems.push('Укажите свой условный код без пробелов, например R01.')
  if (!doc.text.trim()) problems.push('Вставьте обезличенный текст OCR.')
  else if (textProblem(doc.text)) problems.push('Допустимо 500 строк OCR по 512 символов и до 32 000 знаков всего.')
  if (!doc.items.length) problems.push('Добавьте хотя бы один товар.')
  const rows = doc.items.map(checkRow)
  const total = scaled(doc.total,2)
  if (total === null) problems.push('Укажите итог чека с точностью до копейки.')
  const invalid = rows.flatMap((row,i) => row.error ? [i+1] : [])
  if (invalid.length) problems.push('Проверьте позиции: ' + invalid.join(', ') + '.')
  const sum = !rows.length || rows.some(row => row.price === null) ? null :
    rows.reduce((acc,row) => acc + row.price,0n)
  if (sum !== null && total !== null && sum !== total) {
    problems.push('Сумма строк ' + (sum > total ? 'больше на ' + money(sum-total) : 'меньше на ' + money(total-sum)) + ' ₽.')
  }
  return {rows, problems, sum:sum === null ? null : money(sum), ready:!problems.length,
    balanced:sum !== null && total === sum, total:total === null ? null : money(total)}
}

// Переносы названия, а не объединение одинаковых покупок. Не теряем ни одного числового поля.
export function joinItems(items, index) {
  const a = items[index-1], b = items[index]
  if (!a || !b) throw Error('Выберите строку под продолжением названия.')
  const joined = {name:[a.name.trim(),b.name.trim()].filter(Boolean).join(' ')}
  if (joined.name.length > 512) throw Error('Общее название длиннее 512 знаков.')
  for (const field of ['quantity','price','rate','unit']) {
    if (a[field].trim() && b[field].trim()) throw Error('Поле заполнено дважды. Сохраните повтор покупки отдельной строкой.')
    joined[field] = a[field].trim() || b[field]
  }
  return [...items.slice(0,index-1),joined,...items.slice(index+1)]
}

function rowKey({name, quantity, unit, price}) {
  return JSON.stringify([name.toLowerCase().replace(/\s+/gu,' '), quantity, unit, price])
}

export function compareLabels(first, second) {
  const a = inspectLabels(first), b = inspectLabels(second)
  if (!a.ready || !b.ready) throw Error('Оба черновика должны пройти проверку полей и сумм.')
  if (first.id !== second.id || first.text !== second.text) throw Error('Код чека или исходный текст OCR различаются.')
  if (first.entry === second.entry || first.reviewer.toLowerCase() === second.reviewer.toLowerCase())
    throw Error('Нужны разные разметчики и независимые черновики. Передайте второму человеку пустое задание.')
  const slots = new Map()
  for (const [index, row] of b.rows.entries()) {
    const key = rowKey(row.item)
    if (!slots.has(key)) slots.set(key,[])
    slots.get(key).push(index)
  }
  const mine = [], matched = new Set()
  for (const [index, row] of a.rows.entries()) {
    const other = slots.get(rowKey(row.item))?.shift()
    if (other === undefined) mine.push(index)
    else matched.add(other)
  }
  const theirs = b.rows.flatMap((_,i) => matched.has(i) ? [] : [i])
  return {mine, theirs, totalsMatch:a.total === b.total,
    agrees:!mine.length && !theirs.length && a.total === b.total}
}

export function verifiedLabels(first, second, confirmed) {
  if (confirmed !== true || !second || !compareLabels(first,second).agrees)
    throw Error('Нужны две согласованные разметки и подтверждение сверки с оригиналом.')
  const {rows,total} = inspectLabels(first)
  return [{id:first.id, review:'verified', text:first.text, total, items:rows.map(row => row.item)}]
}
