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

export const optionalCodes = ['F1','V1','M1','M2','M3']
const packageCodes = ['participation','privacy','research', ...optionalCodes]
const digestPattern = /^[0-9a-f]{64}$/
const filled = value => typeof value === 'string' && value.trim().length > 0

export function hasTerms({terms, version, terms_digest, documents}) {
  return filled(terms) && filled(version) && digestPattern.test(terms_digest)
    && Array.isArray(documents) && documents.length === packageCodes.length
    && packageCodes.every(code => documents.some(doc => doc?.code === code
      && filled(doc.title) && filled(doc.version) && digestPattern.test(doc.digest)
      && doc.required === (code === 'participation' || code === 'research')
      && (doc.available === true ? filled(doc.text) : doc.available === false && optionalCodes.includes(code))))
}

export function canRevoke(data, code) {
  if (!canWithdraw(data.state) || !optionalCodes.includes(code)) return false
  const records = data.history?.filter(row => row.code === code)
  return Boolean(records?.length && records.every(row => row.decision === 'accepted'))
}

// Белый список полей: не копируем профиль, циклы закупок или служебные поля ответа.
export function pilotCopy({state, version, terms_digest, documents = [], history = []}) {
  return {
    version, terms_digest,
    documents: state === 'withdrawn' ? [] : documents.map(({code,title,text,version,digest}) =>
      ({code,title,text,version,digest})),
    history: history.map(({code,decision,version,digest,at}) => ({code,decision,version,digest,at})),
  }
}

// Только явные решения. Статус списка, просмотр и переходы не являются событиями пилота.
export function pilotPayload(snapshot, action, input = {}) {
  if (!snapshot) return null
  const {state, version, terms_digest, cycles} = snapshot
  if (action === 'withdraw' && canWithdraw(state) && input.withdraw === true) return {}
  if (action === 'revoke' && canRevoke(snapshot, input.code)) return {code:input.code}
  if (action === 'start' && state === 'consented') return {}
  if (action === 'consent' && state === 'invited' && hasTerms(snapshot) && input.terms_digest === terms_digest
      && input.accepted === true && input.eligible === true && input.research === true && input.version === version) {
    const {optional} = input
    if (!Array.isArray(optional) || new Set(optional).size !== optional.length ||
        !optional.every(code => optionalCodes.includes(code) &&
          snapshot.documents.some(doc => doc.code === code && doc.available === true && doc.required === false))) return null
    return {accepted:true, eligible:true, research:true, version, terms_digest, optional}
  }
  if (action === 'confirm' && state === 'active' &&
      cycles?.some(c => c.cycle_id === input.cycle_id && c.can_confirm === true && !c.confirmed) &&
      input.new_plan === true && input.confirmed_main === true &&
      helpOptions.some(([value]) => value === input.assistance)) {
    return {cycle_id:input.cycle_id, new_plan:true, confirmed_main:true, assistance:input.assistance}
  }
  return null
}

export function checkPilotSession(user) {
  const group = pilotGroup(user)
  const current = readSession()
  if (!group || group !== pilotGroup(current) || user.id !== current.id || user.token !== current.token)
    throw new Error('Профиль изменился. Откройте настройки заново.')
  return group
}

export function submitPilot(user, snapshot, action, input) {
  const group = checkPilotSession(user)
  const body = pilotPayload(snapshot, action, input)
  if (!body) throw new Error('Действие недоступно. Обновите статус участия.')
  return request('/groups/' + group + '/pilot/' + action, {method:'POST', body})
}
