import { voiceProducts } from './voiceProducts.js'

export const replayMessage = 'Этот импорт уже обрабатывался. Ничего не добавлено. Проверьте историю кладовой.'

export async function submitImport(body, send, ask) {
  try {
    return await send(body)
  } catch (error) {
    const id = error.detail?.action_id
    if (!body.receipt || error.status !== 409 || error.detail?.code !== 'receipt_undone' ||
        !Number.isSafeInteger(id) || id <= 0) throw error
    if (!ask('Зачисление этого чека отменено. Зачислить выбранные позиции заново? Количество позиций: ' +
      body.items.length + '.')) return null
    // Только одна попытка. Новая отмена требует нового подтверждения.
    return send({...body, restore_action_id:id})
  }
}

export function correction(text) {
  const words = text.trim().toLowerCase()
  const price = /^цена\s+(\d{1,9}(?:[.,]\d{1,2})?)(?:\s+руб(?:ль|ля|лей))?$/u.exec(words)
  if (price) return {price:price[1].replace(',', '.')}
  if (words.startsWith('название ') && words.length <= 521) return {name:words.slice(9).trim()}
  if (!words || words.length > 512 || /^(цена|название)(\s|$)/u.test(words)) return null
  const items = voiceProducts(words)
  if (items.length !== 1 || !items[0].quantity) return null
  const {name,quantity,unit} = items[0]
  return {name,quantity:String(quantity),unit}
}

// Сравниваем только подтверждённые товары, не исходный чек. Сохраняем кратность.
function signature(lines) {
  if (!lines.length || lines.some(l => !l.name || !l.unit || !String(l.price ?? '').trim())) return null
  const number = n => Number(String(n).replace(',', '.'))
  return JSON.stringify(lines.map(l => JSON.stringify([
    l.name.trim().toLowerCase().replace(/\s+/gu,' '), number(l.amount ?? l.quantity), l.unit, number(l.price),
  ])).sort())
}

export function previousReceipt(selected, history) {
  const key = signature(selected)
  return key && history.find(row => !row.undone_at && row.lines[0]?.receipt && signature(row.lines) === key)
}

export function fragment(boxes) {
  if (!Array.isArray(boxes) || !boxes.length || boxes.length > 24 ||
      !boxes.every(b => Array.isArray(b) && b.length === 4 &&
        b.every(n => Number.isFinite(n) && n >= 0 && n <= 1) && b[0]<b[2] && b[3]<b[1])) return null
  const top = Math.max(0,Math.min(...boxes.map(b=>b[0]))-.008)
  const bottom = Math.min(1,Math.max(...boxes.map(b=>b[2]))+.008)
  const left = Math.max(0,Math.min(...boxes.map(b=>b[3]))-.015)
  const right = Math.min(1,Math.max(...boxes.map(b=>b[1]))+.015)
  return {top,left,width:right-left,height:bottom-top}
}
