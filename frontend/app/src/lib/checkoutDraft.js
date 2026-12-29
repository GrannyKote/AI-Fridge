import { draftKey } from './formDraft.js'
import { packageKinds } from './packages.js'

export function checkoutDraftKey(user, groupId, purchaseId) {
  return purchaseId ? draftKey(user, groupId, 'checkout:' + purchaseId) : null
}

function editable(row) {
  const {quantity, price, brand, bestBefore, placeId, checked, unknownExpiry,
    unplanned, pack, factEdited, choice, replacement} = row
  return {
    quantity, price, brand, bestBefore, placeId, checked, unknownExpiry, unplanned, pack,
    factEdited, choice, replacement:replacement && {id:replacement.id, name:replacement.name},
  }
}

export function checkoutDraft(rows, extraKey, receipt) {
  // Не сохраняем файл, текст чека, результаты поиска и сообщения с сервера.
  return {
    extraKey, receipt:receipt && {key:receipt.key, count:receipt.count, unresolved:receipt.issues.length},
    rows:rows.map(row => ({
      id:row.id, name:row.name, unit:row.unit, needed:row.needed, planQuantity:row.planQuantity,
      extra:row.extra, ...editable(row),
    })),
  }
}

const isText = value => typeof value === 'string'
const validId = value => Number.isSafeInteger(value) && value > 0

function validRow(row, purchaseId) {
  if (!row || ![row.name, row.unit, row.quantity, row.price, row.placeId, row.bestBefore].every(isText)
      || typeof row.checked !== 'boolean' || !Number.isFinite(row.needed) || row.needed <= 0
      || (row.brand != null && !isText(row.brand))
      || ![null, undefined, 'plan', 'list'].includes(row.choice)
      || [row.unknownExpiry, row.unplanned, row.factEdited].some(x => x != null && typeof x !== 'boolean')) return false
  const {pack, replacement, extra} = row
  if (pack && (!Object.hasOwn(packageKinds, pack.kind) || ![pack.unit, pack.size, pack.count].every(isText))) return false
  if (replacement && (!validId(replacement.id) || !isText(replacement.name))) return false
  if (!extra) return validId(row.id)
  return validId(-row.id) && extra.purchase_id === purchaseId && extra.name === row.name &&
    isText(extra.category) && validId(extra.unit_id) && row.unplanned && !replacement
}

export function readCheckoutDraft(key, purchaseId) {
  if (!key) return null
  try {
    const saved = JSON.parse(localStorage.getItem(key))
    if (!Array.isArray(saved?.rows) || !saved.rows.length ||
        !saved.rows.every(row => validRow(row, purchaseId)) ||
        new Set(saved.rows.map(row => row.id)).size !== saved.rows.length ||
        !/^extra_[0-9_]{1,70}$/.test(saved.extraKey)) return null
    const receipt = saved.receipt
    if (receipt && (!/^(receipt|delivery)_[a-f0-9]{32}$/.test(receipt.key) ||
        !Number.isInteger(receipt.count) || !Number.isInteger(receipt.unresolved))) return null
    return saved
  } catch { return null }
}

export function resumeCheckout(saved, current) {
  const previous = new Map(saved.rows.map(r => [r.id, r]))
  let changed = false
  const rows = current.map(row => {
    const old = previous.get(row.id)
    if (!old || old.unit !== row.unit || old.name !== row.name || old.needed !== row.needed) {
      changed = true
      return {...row, checked:false}
    }
    previous.delete(row.id)
    const patch = editable(old)
    if (old.planQuantity !== row.planQuantity) {
      changed = true
      patch.choice = null
      if (!old.factEdited && !old.pack) patch.quantity = row.quantity
    }
    return {...row, ...patch}
  })
  for (const old of previous.values()) {
    if (old.extra) rows.push({...old, category:old.extra.category, errors:{}})
    else changed = true
  }
  const receipt = saved.receipt && {
    key:saved.receipt.key, count:saved.receipt.count,
    issues:saved.receipt.unresolved ? ['Перепроверьте позиции: при импорте были несовпадения.'] : [],
  }
  return {rows, changed, receipt}
}
