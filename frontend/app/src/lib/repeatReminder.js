export function reminderKey(user) {
  const group = user.groups?.[0]
  return user.id && group?.id ? ['pd34',group.data_mode,user.id,group.id].join(':') : null
}

export function readReminder(key) {
  try {
    const value = key && JSON.parse(localStorage.getItem(key))
    if ([7,14].includes(value?.days)) return value
  } catch { /* Без сохранённого согласия не показываем. */ }
  return {days:0}
}

export function writeReminder(key, value) {
  if (!key) return false
  try {
    if ([7,14].includes(value.days)) localStorage.setItem(key,JSON.stringify(value))
    else localStorage.removeItem(key)
    return true
  } catch { return false }
}

export function dueReminder(settings, purchase, now = new Date()) {
  if (![7,14].includes(settings.days) || purchase?.status !== 'completed' ||
      !purchase.actual_date || settings.dismissed === purchase.id) return false
  const date = new Date(purchase.actual_date)
  date.setDate(date.getDate()+settings.days)
  return now >= date
}
