import { draftKey, writeDraft } from './formDraft.js'
import { packageTotal } from './packages.js'
import { toIsoDate } from './pantry.js'
import { receiptCategory } from './receiptCategories.js'

export const measures = ['шт','г','кг','мл','л']
const normalize = name => name.trim().replace(/\s+/g,' ').toLowerCase()
const numeric = text => Number(text.replace(',', '.'))
const quantityIn = (line, unit) => packageTotal({size:line.quantity, unit:line.unit, count:1}, unit)

export function memoryKey(user, groupId) {
  return draftKey(user, groupId, 'import-corrections')
}

export function readCorrections(key) {
  if (!key) return []
  try {
    const list = JSON.parse(localStorage.getItem(key))
    return Array.isArray(list) ? list.filter(entry => entry &&
      [entry.key,entry.name,entry.category,entry.placeId].every(s => typeof s === 'string' && s.length <= 530)) : []
  } catch { return [] }
}

export function rememberCorrections(key, lines) {
  const pending = new Map()
  for (const line of lines) {
    if (!line.checked || !line.memoryId || !line.remember || !line.name.trim() || line.replacement) continue
    const id = line.memoryId
    const entry = {key:id,name:line.name.trim(),category:line.category,placeId:line.placeId}
    const previous = pending.get(id)
    if (previous === null || (previous && (normalize(previous.name) !== normalize(entry.name)
        || previous.category !== entry.category || previous.placeId !== entry.placeId))) {
      pending.set(id,null)
    } else pending.set(id,entry)
  }
  if (!pending.size) return true
  const records = new Map(readCorrections(key).map(entry => [entry.key, entry]))
  let conflict = false
  for (const [id,entry] of pending) {
    if (!entry) {
      conflict = true
      continue
    }
    records.delete(id)
    records.set(id,entry)
  }
  return writeDraft(key, [...records.values()].slice(-150)) && !conflict
}

export function forgetCorrection(key, id) {
  return writeDraft(key, readCorrections(key).filter(entry => entry.key !== id))
}

export function isReceiptPdf(file) {
  return file?.type === 'application/pdf' || (!file?.type && /\.pdf$/i.test(file?.name || ''))
}

export function validatePhoto(file, mode) {
  if (mode === 'receipt' && isReceiptPdf(file)) {
    if (!file.size || file.size > 8 * 1024 * 1024) throw new Error('Выберите непустой PDF до 8 МиБ.')
    return
  }
  if (!['image/jpeg','image/png','image/webp'].includes(file.type))
    throw new Error('Выберите JPEG, PNG или WebP.')
  if (!file.size || file.size > 8 * 1024 * 1024) throw new Error('Выберите непустое фото до 8 МиБ.')
}

export function captureForm(mode, file, text, crop=null) {
  const form = new FormData()
  if (crop && (mode !== 'receipt' || !file || isReceiptPdf(file))) throw new Error('Выберите фотографию чека.')
  if (file) {
    validatePhoto(file,mode)
    form.append('file',file,isReceiptPdf(file) ? 'receipt.pdf' : 'image')
    if (crop) form.append('crop',JSON.stringify(crop))
  } else {
    if (mode === 'appearance') throw new Error('Для распознавания по виду выберите фото.')
    if (!text.trim()) throw new Error('Введите текст или выберите фото.')
    form.append('text',text.trim())
  }
  return form
}

export function fiscalCheck(receipt, selected) {
  if (!receipt || !selected.length) return ''
  if (selected.some(line => !line.price.trim() || !Number.isFinite(numeric(line.price)) || numeric(line.price) < 0))
    return 'Для сверки суммы не хватает цен отмеченных позиций.'
  const total = selected.reduce((value,line) => value + Math.round(numeric(line.price) * 100), 0)
  if (total === Math.round(receipt.total * 100)) return 'Сумма отмеченных строк совпадает с QR.'
  return 'Отмечено на ' + (total/100).toLocaleString('ru-RU') + ' ₽. Сумма отличается от QR. Проверьте товары и скидки.'
}

export function captureItems(result) {
  if (result.mode === 'qr' || result.mode === 'expiry') return []
  if (result.mode === 'barcode' && result.code)
    return [{name:'', barcode:result.code, raw:'Штрихкод ' + result.code}]
  return (result.items || []).map(item => ({ ...item, captureMode: result.mode }))
}

const placeByCategory = {
  'Молочные':'Холодильник', 'Яйца':'Холодильник', 'Мясо и рыба':'Холодильник',
  'Крупы и макароны':'Бакалея', 'Соусы и специи':'Специи', 'Хлеб и выпечка':'Шкаф',
}

export function suggestPlace(name, category, places, products) {
  const matches = products.filter(p => normalize(p.name) === normalize(name) &&
    (!category || p.category === category) && !p.needs_review)
  const ids = new Set(matches.map(p => p.storage_place_id).filter(Boolean))
  if (ids.size === 1 && places.some(p => ids.has(p.id)))
    return {placeId:String([...ids][0]), hint:'Как в кладовой'}
  const place = places.find(p => p.name === placeByCategory[category])
  return place ? {placeId:String(place.id), hint:'По категории'} : {placeId:'', hint:''}
}

// Only for suggestions against the purchase plan. Never use this key to store
// corrections, identify stock or bypass the final exact-target validation.
const receiptAbbreviations = new Map([
  ['кеф', 'кефир'], ['твор', 'творог'], ['смет', 'сметана'],
  ['картоф', 'картофель'], ['огур', 'огурцы'], ['греч', 'гречка'],
])

function planName(name) {
  const key = normalize(name).normalize('NFC')
    .replace(/[«»“”„]/g, '"')
    .replace(/[‐‑]/g, '-')
    .replace(/(\d) %/g, '$1%')
    .replace(/(\d)\.(\d{1,2})%/g, '$1,$2%')
  const short = /^([а-яё]+)\.?( \d{1,2}(?:,\d{1,2})?%)?$/.exec(key)
  if (short && receiptAbbreviations.has(short[1]))
    return receiptAbbreviations.get(short[1]) + (short[2] || '')
  // «мол.» on its own may also mean «молотый». Require milk-specific context.
  return key.replace(/^мол\.? (?=\d{1,2}(?:,\d{1,2})?%$|(?:ультра)?паст\.?(?: |$))/, 'молоко ')
    .replace(/^молоко паст\.?(?= |$)/, 'молоко пастеризованное')
    .replace(/^молоко ультрапаст\.?(?= |$)/, 'молоко ультрапастеризованное')
}

function planMatches(rows, name, item, exactOnly) {
  if (!name.trim()) return []
  const candidates = rows.filter(row => !row.replacement)
  const exact = normalize(name)
  if (exactOnly) return candidates.filter(row => normalize(row.name) === exact)
  const key = planName(name)
  const matches = candidates.filter(row => planName(row.name) === key)
  // Never break a tie using units, available stock, ordering or a closer spelling.
  if (matches.length !== 1 || normalize(matches[0].name) === exact) return matches
  const row = matches[0]
  return measures.includes(item.unit) && measures.includes(row.unit) && quantityIn(item, row.unit)
    ? matches : []
}

export function searchBaseNames(names, query) {
  const fold = value => normalize(value).replaceAll('ё','е')
  const key = fold(query)
  if (key.length < 2) return []
  return names.filter(name => fold(name).split(' ').some(word => word.startsWith(key)) ||
    fold(name).startsWith(key)).slice(0,5)
}

export function proposeLine(item, {rows, products, places, corrections, pantry, categories}) {
  const memoryId = item.barcode ? 'barcode:' + item.barcode : item.name?.trim() ? 'name:' + normalize(item.name) : ''
  const known = corrections.find(entry => entry.key === memoryId)
  const name = known?.name || item.name?.trim() || ''
  const otherMode = item.captureMode && item.captureMode !== 'receipt'
  const matches = planMatches(rows, name, item, pantry || known || item.manual || item.barcode || otherMode)
  const row = matches.length === 1 ? matches[0] : null
  const same = products.filter(p => normalize(p.name) === normalize(row?.name || name))
  const suggestion = receiptCategory(item, {categories, known, row, same, ambiguous:matches.length > 1, pantry})
  const showHints = item.captureMode === 'receipt' && !item.manual && !item.barcode && !known && !matches.length
  const choices = showHints ? [...new Set([item.suggested_name,
    ...(Array.isArray(item.suggested_names) ? item.suggested_names : [])]
    .filter(n => typeof n === 'string' && n.trim() && n !== name))].slice(0,3) : []
  const place = known?.placeId && places.some(p => String(p.id) === known.placeId)
    ? {placeId:known.placeId, hint:'Запомнено на устройстве'}
    : row?.placeId ? {placeId:row.placeId, hint:'Из списка'} : suggestPlace(name,suggestion.category,places,products)
  return {
    name:row?.name || name, ...suggestion, ...place, raw:item.raw || '', memoryId,
    receiptLine:item.captureMode === 'receipt' && !item.manual && !item.barcode,
    billing:item.captureMode === 'receipt' && Number.isFinite(item.unit_price) &&
      (Number.isFinite(item.discount) || Number.isFinite(item.discount_percent))
      ? {rate:item.unit_price,discount:item.discount,percent:item.discount_percent} : null,
    suggestedName:choices[0] || '', nameChoices:choices,
    remembered:Boolean(known), remember:false, checked:item.manual || (!pantry && Boolean(row)),
    quantity:item.quantity == null ? '' : String(item.quantity),
    unit:measures.includes(item.unit) ? item.unit : '', price:item.price == null ? '' : String(item.price),
    bestBefore:'', target:row ? String(row.id) : '', ambiguous:matches.length > 1,
    inStock:same.some(p => p.remaining > 0),
  }
}

export function importProblem(line, lines, rows, pantry = false) {
  if (!line.name.trim()) return 'Укажите название'
  if (!line.quantity.trim() || !measures.includes(line.unit) || !quantityIn(line,line.unit))
    return 'Проверьте количество и единицу'
  if (line.price.trim() && !(Number.isFinite(numeric(line.price)) && numeric(line.price) >= 0))
    return 'Проверьте цену'
  if (line.bestBefore && !toIsoDate(line.bestBefore)) return 'Проверьте срок'
  if (pantry && !line.bestBefore && !line.unknownExpiry) return 'Укажите срок или отметьте «Не знаю срок»'
  if (!pantry && !line.target) return 'Выберите позицию списка или внеплановый товар'
  if (pantry || line.target === 'extra') {
    if (!line.category) return 'Выберите категорию'
    if (lines.some(other => other !== line && other.checked && normalize(other.name) === normalize(line.name))
        && !line.distinct) return 'Повтор названия: исключите дубль или подтвердите отдельную партию'
    return ''
  }
  const row = rows.find(r => String(r.id) === line.target)
  if (!row || row.replacement || normalize(line.name) !== normalize(row.name)) return 'Проверьте соответствие списку'
  if (lines.some(other => other !== line && other.checked && other.target === line.target))
    return 'Две строки относятся к одной позиции. Исключите дубль или выделите отдельную партию'
  return quantityIn(line,row.unit) ? '' : 'Разные единицы. Масса, объём и штуки не взаимозаменяемы'
}

export function pantryImport(lines, units, operationId) {
  const selected = lines.filter(line => line.checked)
  if (!selected.length || selected.length > 100) throw new Error('Выберите от 1 до 100 позиций.')
  const items = selected.map(line => {
    const reason = importProblem(line,lines,[],true)
    if (reason) throw new Error(reason)
    const unitId = units.find(unit => unit.name === line.unit)?.id
    if (!unitId) throw new Error('Проверьте доступные единицы.')
    return {
      name:line.name.trim(), category:line.category, quantity:numeric(line.quantity), unit_id:unitId,
      best_before:line.unknownExpiry ? null : line.bestBefore,
      price:line.price.trim() ? numeric(line.price) : null,
      storage_place_id:line.placeId ? Number(line.placeId) : null,
    }
  })
  return {operation_id:operationId, items}
}

export function mergeImport(rows, lines, {purchaseId, units, onlyImported}) {
  const selected = lines.filter(line => line.checked)
  if (!selected.length) throw new Error('Выберите товары для переноса.')
  const next = rows.map(row => onlyImported ? {...row, checked:false} : row)
  let nextId = Math.min(0,...rows.map(r => r.id))
  for (const line of selected) {
    const reason = importProblem(line, lines, rows)
    if (reason) throw new Error(reason)
    const extra = line.target === 'extra'
    const index = extra ? next.length : next.findIndex(row => String(row.id) === line.target)
    if (extra) {
      const unitId = units.find(u => u.name === line.unit)?.id
      if (!purchaseId || !unitId) throw new Error('Не удалось найти единицу или открытую закупку.')
      next.push({
        id:--nextId, name:line.name.trim(), category:line.category, unit:line.unit,
        unplanned:true, needed:numeric(line.quantity), bestBefore:'', placeId:'', price:'',
        extra:{purchase_id:purchaseId, name:line.name.trim(), category:line.category, unit_id:unitId},
      })
    }
    const row = next[index]
    next[index] = {
      ...row, checked:true, factEdited:true, pack:null, errors:{}, quantity:quantityIn(line,row.unit),
      // Ephemeral: neither checkoutDraft nor checkoutItem serializes these fields.
      memoryId:line.remember ? line.memoryId : '', remember:Boolean(line.remember),
      price:line.price.trim() || row.price, placeId:line.placeId || row.placeId,
      ...(line.bestBefore && {bestBefore:line.bestBefore, unknownExpiry:false}),
    }
  }
  return next
}
