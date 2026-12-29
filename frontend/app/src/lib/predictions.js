import { request } from '../api/client.js'
import { readSession } from '../auth/sessionStore.js'
import { activeList, listScope, manualEntry, pendingList } from './listSync.js'
import { formatNumber, formatShortDate, toIsoDate } from './pantry.js'

export function estimateDate(date, fallback = 'Нет оценки') {
  const iso = toIsoDate(date)
  return iso ? formatShortDate(iso) : fallback
}

export function estimateAmount(value, unit, fallback = 'Нет оценки') {
  return Number.isFinite(value) && unit ? formatNumber(value).replace('.', ',') + ' ' + unit : fallback
}

export async function loadPredictions(groupId, signal) {
  const data = await request('/groups/' + groupId + '/predictions', {signal})
  if (data?.group_id !== groupId || !Array.isArray(data.products) || !Array.isArray(data.recommendations))
    throw new Error('Не удалось проверить прогноз семьи. Обновите страницу.')
  return data
}

function assertCurrent(user, groupId) {
  const scope = listScope(user, groupId)
  const session = readSession()
  if (!scope || !session || listScope(session,session.groups?.[0]?.id) !== scope)
    throw new Error('Семья или аккаунт изменились. Обновите страницу.')
  if (pendingList(localStorage,scope).length)
    throw new Error('Сначала отправьте сохранённые правки на вкладке «Покупки».')
}

function unchanged(before, after, keys) {
  return before && after && keys.every(key => before[key] === after[key])
}

// Сопоставляем конкретную подсказку, а не пересчитываем серверные правила на устройстве.
export function predictionProduct(previous, item, fresh, snapshot, units, userId) {
  const sameProduct = row => row.product_id === item.product_id && row.unit === item.unit
  const updated = fresh.recommendations.find(sameProduct)
  const product = fresh.products.find(sameProduct)
  const purchaseId = activeList(snapshot.purchase) ? snapshot.purchase.id : null
  if (snapshot.actor_id !== userId || snapshot.group_id !== previous.group_id)
    throw new Error('Не удалось подтвердить аккаунт и семью.')
  if (!unchanged(previous,fresh,['group_id','as_of','purchase_id','horizon_days','next_purchase_date']) ||
      fresh.purchase_id !== purchaseId || fresh.cold_start ||
      !unchanged(item,updated,['name','category','quantity','reason']) ||
      !unchanged(previous.products.find(sameProduct),product,
        ['remaining','daily_usage','runout_date','earliest_expiry','reliability']) ||
      product.reliability !== 'ok' || !Number.isFinite(product.remaining) || product.remaining < 0 ||
      !(product.daily_usage > 0) || !(item.quantity > 0) || !Number.isFinite(item.quantity))
    throw new Error('Прогноз или закупка изменились. Обновите прогноз и проверьте предложение заново.')
  const normalize = name => name.trim().replace(/\s+/g,' ').toLowerCase()
  if (snapshot.items.some(row => normalize(row.name) === normalize(item.name)))
    throw new Error('Такое название уже есть в покупках. Сверьте количество в списке.')
  const unit = units.find(row => row.name === item.unit)
  if (!unit?.id || !item.category?.trim() || !item.product_id)
    throw new Error('Проверьте продукт, категорию и единицу в покупках.')
  return {product_id:item.product_id, name:item.name, category:item.category,
    unit_id:unit.id, quantity:item.quantity}
}

export async function confirmPrediction(user, data, item, signal) {
  const groupId = data.group_id
  const base = '/groups/' + groupId + '/purchase/'
  assertCurrent(user, groupId)
  const [fresh, snapshot, units] = await Promise.all([
    loadPredictions(groupId, signal), request(base + 'sync', {signal}), request('/units', {signal}),
  ])
  assertCurrent(user, groupId)
  signal.throwIfAborted()
  const product = predictionProduct(data, item, fresh, snapshot, units, user.id)
  const {body} = manualEntry(user.id, snapshot.purchase, 'add', {product, prediction_day:data.as_of}, item.name)
  // Не ставим прогноз в офлайн-очередь: позже остаток уже может быть другим.
  const result = await request(base + 'manual', {method:'POST', body, signal})
  if (!result?.purchase_id) throw new Error('Нет подтверждения сервера. Сверьте список покупок.')
}
