export function draftKey(user, groupId, kind) {
  const group = user.groups?.find(g => g.id === groupId)
  return user.id && group?.id && kind
    ? ['pd41', 'v1', group.data_mode, user.id, group.id, kind].join(':')
    : null
}

export function readDraft(key) {
  if (!key) return null
  try {
    const row = JSON.parse(localStorage.getItem(key))
    if (typeof row?.name !== 'string') return null
    if (key.endsWith(':meal')) {
      if (typeof row.planned_at !== 'string' || row.portions == null ||
          (row.ingredients != null && (!Array.isArray(row.ingredients) ||
            !row.ingredients.every(i => typeof i?.name === 'string')))) return null
    } else if (typeof row.quantity !== 'string' || typeof row.category !== 'string') return null
    return row
  } catch { return null }
}

export function writeDraft(key, value) {
  if (!key) return false
  try {
    if (value == null) localStorage.removeItem(key)
    else localStorage.setItem(key, JSON.stringify(value))
    return true
  } catch { return false }
}
