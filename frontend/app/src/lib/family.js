export function withActiveFamily(user, groups, selectedId) {
  const active = groups.find(group => group.id === selectedId)
  if (!active) throw new Error('Семья недоступна. Обновите список семей.')
  return { ...user, groups: [active, ...groups.filter(group => group.id !== selectedId)] }
}

export function rememberFamily(user) {
  const group = user.groups?.[0]
  if (!group) return
  try {
    localStorage.setItem('active-family:' + user.id, JSON.stringify([group.id, group.data_mode]))
  } catch { /* Сессия продолжает работать и без сохранённого выбора. */ }
}

export function restoreFamily(user) {
  try {
    const saved = localStorage.getItem('active-family:' + user.id)
    if (!saved) return user
    const [id, mode] = JSON.parse(saved)
    if (user.groups?.some(group => group.id === id && group.data_mode === mode)) {
      return withActiveFamily(user, user.groups, id)
    }
  } catch { /* Доступны только семьи из свежего ответа сервера. */ }
  return user
}

export function invitationCode(input) {
  const value = input.trim()
  if (/^[A-Za-z0-9_-]{22}$/.test(value)) return value
  try {
    const url = new URL(value)
    const code = new URLSearchParams(url.hash.slice(1)).get('invite')
    return ['https:', 'http:'].includes(url.protocol) && url.pathname === '/settings'
      && /^[A-Za-z0-9_-]{22}$/.test(code) ? code : ''
  } catch {
    return ''
  }
}

export function readInvitation({ location, history }) {
  if (location.pathname !== '/settings' || !location.hash.startsWith('#invite=')) return ''
  const code = invitationCode(location.href)
  history.replaceState(history.state, '', '/settings#family')
  return code
}

export function preferenceLabels(input) {
  const labels = input.split(/[,;\n]/).map(item => item.trim()).filter(Boolean)
  if (labels.length > 40 || labels.some(label => label.length > 80)) {
    throw new Error('Укажите не более 40 названий в каждом поле, до 80 символов в названии.')
  }
  return labels
}
