const normalize = name => name.trim().toLowerCase().replace(/\s+/g, ' ')
const scales = {г:['г',1], кг:['г',1000], мл:['мл',1], л:['мл',1000], шт:['шт',1]}

export function importReceipt(input, rows) {
  if (!input || !/^receipt_[a-f0-9]{32}$/.test(input.operation_id) ||
      !['file','photo','voice','label','barcode'].includes(input.source) || !Array.isArray(input.items) ||
      !input.items.length || input.items.length > 500) throw new Error('Нужен подтверждённый JSON стенда, до 500 строк')
  const counts = new Map()
  const matches = new Map()
  const issues = []
  for (const item of input.items) {
    if (!item || typeof item.name !== 'string' || !item.name.trim() || item.name.length > 512)
      throw new Error('В файле есть строка без корректного названия')
    const key = normalize(item.name)
    counts.set(key, (counts.get(key) || 0) + 1)
  }
  for (const item of input.items) {
    const key = normalize(item.name)
    const candidates = rows.filter(r => normalize(r.name) === key)
    const row = candidates[0]
    const source = Object.hasOwn(scales, item.unit) ? scales[item.unit] : null
    const target = row && scales[row.unit]
    let reason
    if (!row) reason = 'нет в списке'
    else if (candidates.length !== 1 || counts.get(key) !== 1) reason = 'повтор или несколько совпадений'
    else if (!source || !target || source[0] !== target[0]) reason = 'уточните единицу'
    else if (!Number.isFinite(item.quantity) || item.quantity <= 0 || item.quantity > 1e9 ||
      (item.unit === 'шт' && !Number.isInteger(item.quantity))) reason = 'уточните количество'
    else if (item.price != null && (!Number.isFinite(item.price) || item.price < 0)) reason = 'уточните цену'
    if (reason) issues.push(item.name + ': ' + reason)
    else matches.set(row.id, {
      quantity:String(Number((item.quantity * source[1] / target[1]).toPrecision(15))),
      price:item.price == null ? '' : String(item.price),
    })
  }
  return {
    key:input.operation_id, count:matches.size, issues,
    rows:rows.map(row => matches.has(row.id)
      ? {...row, ...matches.get(row.id), pack:null, checked:true, errors:{}}
      : {...row, checked:false, errors:{}}),
  }
}
