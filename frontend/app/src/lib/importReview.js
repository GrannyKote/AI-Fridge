import { draftKey, writeDraft } from './formDraft.js'
import { packageTotal } from './packages.js'
import { toIsoDate } from './pantry.js'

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
  const records = new Map(readCorrections(key).map(entry => [entry.key, entry]))
  for (const line of lines) {
    if (!line.checked || !line.memoryId || !line.remember || !line.name.trim()) continue
    const id = line.memoryId
    records.delete(id)
    records.set(id, {key:id, name:line.name.trim(), category:line.category, placeId:line.placeId})
  }
  return writeDraft(key, [...records.values()].slice(-150))
}

export function forgetCorrection(key, id) {
  return writeDraft(key, readCorrections(key).filter(entry => entry.key !== id))
}

export function validatePhoto(file) {
  if (!['image/jpeg','image/png','image/webp'].includes(file.type))
    throw new Error('Выберите JPEG, PNG или WebP.')
  if (!file.size || file.size > 8 * 1024 * 1024) throw new Error('Выберите непустое фото до 8 МиБ.')
}

export function captureForm(mode, file, text) {
  const form = new FormData()
  if (file) {
    validatePhoto(file)
    form.append('file',file)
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
  return result.items || []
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

export function proposeLine(item, {rows, products, places, corrections, pantry}) {
  const memoryId = item.barcode ? 'barcode:' + item.barcode : item.name?.trim() ? 'name:' + normalize(item.name) : ''
  const known = corrections.find(entry => entry.key === memoryId)
  const name = known?.name || item.name?.trim() || ''
  const matches = rows.filter(row => !row.replacement && normalize(row.name) === normalize(name))
  const row = matches.length === 1 ? matches[0] : null
  const same = products.filter(p => normalize(p.name) === normalize(name))
  const categories = new Set(same.map(p => p.category).filter(Boolean))
  const category = row?.category || known?.category || (categories.size === 1 ? [...categories][0] : '')
  const place = known?.placeId && places.some(p => String(p.id) === known.placeId)
    ? {placeId:known.placeId, hint:'Запомнено на устройстве'}
    : row?.placeId ? {placeId:row.placeId, hint:'Из списка'} : suggestPlace(name,category,places,products)
  return {
    name:row?.name || name, category, ...place, raw:item.raw || '', memoryId,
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
      price:line.price.trim() || row.price, placeId:line.placeId || row.placeId,
      ...(line.bestBefore && {bestBefore:line.bestBefore, unknownExpiry:false}),
    }
  }
  return next
}
