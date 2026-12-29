import { request } from '../api/client.js'
import { readSession } from '../auth/sessionStore.js'

export const helpOptions = [
  ['none', 'Справились сами или с помощью семьи'],
  ['technical', 'Команда только восстановила доступ или устранила технический сбой'],
  ['guided', 'Команда подсказывала шаги или исправляла данные'],
  ['unknown', 'Не могу точно сказать'],
]

export function pilotGroup(user) {
  const group = user?.groups?.[0]
  return !user?.is_admin && group?.data_mode === 'real' && Number.isSafeInteger(group.id)
    ? group.id : null
}

export function canWithdraw(state) {
  return ['consented', 'active', 'ended'].includes(state)
}

export function hasTerms(data) {
  return Boolean(data.terms?.trim() && data.version?.trim() && /^[0-9a-f]{64}$/.test(data.terms_digest))
}

// Только явные решения. Статус списка, просмотр и переходы не являются событиями пилота.
export function pilotPayload(snapshot, action, input = {}) {
  if (!snapshot) return null
  const {state, version, terms_digest, cycles} = snapshot
  if (action === 'withdraw' && canWithdraw(state) && input.withdraw === true) return {}
  if (action === 'start' && state === 'consented') return {}
  if (action === 'consent' && state === 'invited' && hasTerms(snapshot) && input.terms_digest === terms_digest
      && input.accepted === true && input.eligible === true && input.version === version) {
    return {accepted:true, eligible:true, version, terms_digest}
  }
  if (action === 'confirm' && state === 'active' &&
      cycles?.some(c => c.cycle_id === input.cycle_id && c.can_confirm === true && !c.confirmed) &&
      input.new_plan === true && input.confirmed_main === true &&
      helpOptions.some(([value]) => value === input.assistance)) {
    return {cycle_id:input.cycle_id, new_plan:true, confirmed_main:true, assistance:input.assistance}
  }
  return null
}

export function submitPilot(user, snapshot, action, input) {
  const group = pilotGroup(user)
  const current = readSession()
  if (!group || group !== pilotGroup(current) || user.id !== current.id || user.token !== current.token)
    throw new Error('Профиль изменился. Откройте настройки заново.')
  const body = pilotPayload(snapshot, action, input)
  if (!body) throw new Error('Действие недоступно. Обновите статус участия.')
  return request('/groups/' + group + '/pilot/' + action, {method:'POST', body})
}
