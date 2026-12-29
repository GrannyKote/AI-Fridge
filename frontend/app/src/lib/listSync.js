import { draftKey } from './formDraft.js'

export const listScope = (user, group) => draftKey(user, group, 'list-sync-v1')
export const activeList = p => ['planned', 'partial'].includes(p?.status)
export const actions = {
  add:'Добавление', revise:'Изменение количества', remove:'Удаление', menu:'Добавление из меню',
  approve:'Согласование списка', repeat:'Повтор списка', date:'Назначение даты',
  checkout:'Частичная покупка', complete:'Покупки зачислены, закупка завершена',
  finish:'Завершение закупки', cancel:'Отмена закупки', next:'Открытие следующей закупки',
}

export function activityLabel(event) {
  return (event.author || 'Автор неизвестен') + ' · ' + (actions[event.action] || 'Правка списка') +
    (event.name ? ': ' + event.name : '')
}

export function cachedList(storage, scope, actor, group) {
  try {
    const data = JSON.parse(storage.getItem(scope))
    return data?.actor_id === actor && data.group_id === group && data.savedAt &&
      [data.items, data.changes, data.units, data.categories].every(Array.isArray) ? data : null
  } catch { return null }
}

export function saveList(storage, scope, data) {
  try {
    if (!scope) return false
    if (data) storage.setItem(scope, JSON.stringify(data))
    else storage.removeItem(scope)
    return true
  } catch { return false }
}

// Отдельный ключ на правку: другая вкладка не должна затереть всю очередь.
export function pendingList(storage, scope) {
  const entries = []
  for (let i = 0; i < storage.length; i++) {
    const key = storage.key(i)
    if (!key?.startsWith(scope + ':op:')) continue
    const entry = JSON.parse(storage.getItem(key))
    if (!entry?.body?.operation_id || key !== scope + ':op:' + entry.body.operation_id)
      throw new Error('Повреждена локальная очередь')
    entries.push(entry)
  }
  return entries.sort((a, b) => a.at - b.at)
}

export function storeChange(storage, scope, entry) {
  if (!scope) throw new Error('Не выбрана семья')
  storage.setItem(scope + ':op:' + entry.body.operation_id, JSON.stringify(entry))
}

export function removeChange(storage, scope, entry) {
  storage.removeItem(scope + ':op:' + entry.body.operation_id)
}

export function manualEntry(actor, purchase, action, fields, label) {
  const operation_id = Array.from(crypto.getRandomValues(new Uint8Array(16)),
    n => n.toString(16).padStart(2, '0')).join('')
  return { at:Date.now(), label, body:{ actor_id:actor, operation_id, action,
    purchase_id:purchase?.id ?? null, opening:!activeList(purchase), ...fields } }
}

export function conflictText(entry, snapshot) {
  if (!entry?.target || !snapshot) return ''
  if (entry.body.purchase_id !== snapshot.purchase?.id || !activeList(snapshot.purchase))
    return 'Прежняя закупка уже не открыта.'
  const matches = snapshot.items.filter(row => row.name === entry.target.name && row.unit === entry.target.unit)
  if (matches.length !== 1) return 'Позиция не найдена или есть несколько совпадений.'
  const current = matches[0]
  const editor = current.edits?.at(-1)?.author || current.author
  return 'Сейчас в списке: ' + current.name + ' · ' + current.quantity + ' ' + current.unit +
    (editor ? ' · ' + editor : '')
}

export async function deliver(storage, scope, entries, send) {
  for (const entry of entries) {
    const response = await send(entry.body)
    if (!response?.purchase_id) throw new Error('Нет подтверждения сервера')
    if (entry.body.opening) {
      // Только после подтверждения первого добавления можно привязать следующие
      // добавления из той же офлайн-сессии к созданной на сервере закупке.
      for (const other of pendingList(storage, scope)) {
        if (other.body.operation_id === entry.body.operation_id || !other.body.opening ||
            other.body.purchase_id !== entry.body.purchase_id) continue
        other.body = {...other.body, opening:false, purchase_id:response.purchase_id}
        storeChange(storage, scope, other)
        const next = entries.find(row => row.body.operation_id === other.body.operation_id)
        if (next) next.body = other.body
      }
    }
    removeChange(storage, scope, entry)
  }
}

export function describeUpdate(previous, next) {
  if (!previous) return ''
  const event = next.changes[0]
  if (event && event.id !== previous.changes[0]?.id)
    return activityLabel(event)
  if (next.purchase?.id !== previous.purchase?.id ||
      next.purchase?.status !== previous.purchase?.status ||
      next.purchase?.plan_date !== previous.purchase?.plan_date)
    return 'Изменились данные закупки'
  const added = next.items.find(item => !previous.items.some(old => old.id === item.id))
  if (added) return (added.edits?.at(-1)?.author || added.author || 'Семья') + ' · ' + added.name
  if (next.items.length !== previous.items.length) return 'Состав списка изменился'
  if (next.versions?.[0]?.id && next.versions[0].id !== previous.versions?.[0]?.id)
    return 'Список согласован: ' + next.versions[0].author
  if (next.items.some((row, i) => row.plan_check !== previous.items[i]?.plan_check))
    return 'Изменился расчёт по плану'
  return ''
}
