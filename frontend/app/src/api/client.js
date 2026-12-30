import { readSession } from '../auth/sessionStore.js'

const BASE_URL = import.meta.env?.VITE_API_URL ?? '/api'

function extractMessage(payload, fallback) {
  const detail = payload?.detail

  if (typeof detail === 'string') {
    return detail
  }

  // Ошибка валидации FastAPI приходит списком объектов.
  if (Array.isArray(detail) && detail[0]?.msg) {
    return detail[0].msg
  }

  return fallback
}

// Токен просрочен или подделан — сообщаем об этом приложению, чтобы оно разлогинило.
let unauthorizedHandler = null

export function setUnauthorizedHandler(handler) {
  unauthorizedHandler = handler
}

function headers(body, token) {
  return {
    ...(body ? { 'Content-Type': 'application/json' } : null),
    ...(token ? { Authorization: `Bearer ${token}` } : null),
  }
}

const RETRYABLE_STATUSES = new Set([502, 503, 504])
const MAX_GET_ATTEMPTS = 3

function wait(ms) {
  return new Promise((resolve) => {
    setTimeout(resolve, ms)
  })
}

export async function request(path, { method = 'GET', body, form, attempt = 0, signal } = {}) {
  const token = readSession()?.token
  let response

  try {
    response = await fetch(`${BASE_URL}${path}`, {
      method,
      headers: form ? headers(null, token) : headers(body, token),
      signal,
      body: form ?? (body ? JSON.stringify(body) : undefined),
    })
  } catch {
    if (!signal?.aborted && method === 'GET' && attempt + 1 < MAX_GET_ATTEMPTS) {
      await wait(300 * (attempt + 1))
      return request(path, { method, body, form, signal, attempt: attempt + 1 })
    }
    throw new Error('Сервер недоступен. Проверьте, что бэкенд запущен')
  }

  if (response.status === 204) {
    return null
  }

  const payload = await response.json().catch(() => null)

  if (response.status === 401 && token) {
    unauthorizedHandler?.()
  }

  if (!response.ok) {
    if (
      !signal?.aborted && method === 'GET' &&
      RETRYABLE_STATUSES.has(response.status) &&
      attempt + 1 < MAX_GET_ATTEMPTS
    ) {
      await wait(300 * (attempt + 1))
      return request(path, { method, body, form, signal, attempt: attempt + 1 })
    }
    throw Object.assign(new Error(extractMessage(payload, 'Не удалось выполнить запрос')), {
      status: response.status,
      detail: payload?.detail,
    })
  }

  return payload
}

async function fetchBlob(path) {
  const token = readSession()?.token
  let response

  try {
    response = await fetch(`${BASE_URL}${path}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : undefined,
    })
  } catch {
    throw new Error('Сервер недоступен. Проверьте, что бэкенд запущен')
  }

  if (response.status === 401 && token) {
    unauthorizedHandler?.()
  }

  if (!response.ok) {
    const payload = await response.json().catch(() => null)
    throw new Error(extractMessage(payload, 'Не удалось выполнить запрос'))
  }

  return response.blob()
}

function filenameFromDisposition(header) {
  if (!header) {
    return null
  }
  const match = /filename="([^"]+)"/.exec(header)
  return match?.[1] ?? null
}

export const authApi = {
  register: (login, password) =>
    request('/auth/register', {
      method: 'POST',
      body: { login, password, user_agent: navigator.userAgent },
    }),
  login: (login, password) =>
    request('/auth/login', {
      method: 'POST',
      body: { login, password, user_agent: navigator.userAgent },
    }),
}

export const pantryApi = {
  reviewLot: (g, product, remaining) => request('/groups/' + g + '/products/' + product.id + '/review', {
    method:'POST', body:{remaining, expected:product.remaining ?? product.quantity,
      expected_review:!!product.needs_review},
  }),
  undo: (g, id) => request('/groups/' + g + '/stock-actions/' + id + '/undo', {method:'POST'}),
  history: (g, before) => request('/groups/' + g + '/stock-actions' + (before ? '?before=' + before : '')),
  bases: () => request('/catalog/bases'),
  previewReceipt: (groupId, text) =>
    request(`/groups/${groupId}/catalog/receipt-preview`, { method: 'POST', body: { text } }),
  familyAliases: (groupId) => request(`/groups/${groupId}/catalog/aliases`),
  rememberAlias: (groupId, body) =>
    request(`/groups/${groupId}/catalog/aliases`, { method: 'PUT', body }),
  forgetAlias: (groupId, id) =>
    request(`/groups/${groupId}/catalog/aliases/${id}`, { method: 'DELETE' }),
  categories: () => request('/categories'),
  places: () => request('/places'),
  units: () => request('/units'),
  searchProducts: (query, limit = 12) =>
    request(`/products/search?query=${encodeURIComponent(query)}&limit=${limit}`),
  products: (groupId) => request(`/groups/${groupId}/products`),
  reminders: (groupId) => request(`/groups/${groupId}/reminders`),
  markRemindersSeen: (groupId) =>
    request(`/groups/${groupId}/reminders/seen`, { method: 'POST' }),
  usage: (groupId, period) => request(`/groups/${groupId}/usage?period=${period}`),
  addProduct: (groupId, payload) =>
    request(`/groups/${groupId}/products`, { method: 'POST', body: payload }),
  updateProduct: (groupId, itemId, payload) =>
    request(`/groups/${groupId}/products/${itemId}`, { method: 'PATCH', body: payload }),
  moveProducts: (groupId, payload) =>
    request(`/groups/${groupId}/products/move`, { method: 'POST', body: payload }),
  consumeProduct: (groupId, itemId, quantity, expected) =>
    request(`/groups/${groupId}/products/${itemId}/consumption`, {
      method: 'POST',
      body: { quantity, expected },
    }),
  wasteProduct: (groupId, itemId, payload) =>
    request(`/groups/${groupId}/products/${itemId}/waste`, {
      method: 'POST',
      body: payload,
    }),
}

export const newsApi = {
  list: () => request('/news'),
  markSeen: (newsId) => request(`/news/${newsId}/seen`, { method: 'POST' }),
  markPersonalSeen: (personalId) =>
    request(`/news/personal/${personalId}/seen`, { method: 'POST' }),
}

export const adminNewsApi = {
  list: () => request('/admin/news'),
  create: (payload) => request('/admin/news', { method: 'POST', body: payload }),
  get: (newsId) => request(`/admin/news/${newsId}`),
  viewers: (newsId) => request(`/admin/news/${newsId}/seen`),
  update: (newsId, payload) =>
    request(`/admin/news/${newsId}`, { method: 'PATCH', body: payload }),
  remove: (newsId) => request(`/admin/news/${newsId}`, { method: 'DELETE' }),
}

export const adminUsersApi = {
  list: (signal, q = '', offset = 0) => {
    const query = new URLSearchParams({ q: q.trim(), limit: '21', offset: String(offset) })
    return request('/admin/users?' + query, { signal })
  },
  changeRole: (userId, adminRole, expectedRole, reason) =>
    request(`/admin/users/${userId}/role`, {
      method: 'PATCH',
      body: { admin_role: adminRole, expected_role: expectedRole, reason },
    }),
}

export const adminAuditApi = {
  list: (beforeId, signal) => {
    const query = new URLSearchParams({ limit: '30' })
    if (beforeId != null) query.set('before_id', beforeId)
    return request(`/admin/audit?${query}`, { signal })
  },
}

export const adminFeedbackApi = {
  list: () => request('/admin/feedback'),
  get: (feedbackId) => request(`/admin/feedback/${feedbackId}`),
  reply: (feedbackId, payload) =>
    request(`/admin/feedback/${feedbackId}/reply`, { method: 'POST', body: payload }),
  itemUrl: (feedbackId, itemId, { download = false } = {}) =>
    `${BASE_URL}/admin/feedback/${feedbackId}/items/${itemId}${download ? '?download=1' : ''}`,
  fetchItem: (feedbackId, itemId, options) =>
    fetchBlob(
      `/admin/feedback/${feedbackId}/items/${itemId}${options?.download ? '?download=1' : ''}`,
    ),
  async downloadItem(feedbackId, itemId) {
    const token = readSession()?.token
    const response = await fetch(this.itemUrl(feedbackId, itemId, { download: true }), {
      headers: token ? { Authorization: `Bearer ${token}` } : undefined,
    })
    if (!response.ok) {
      const payload = await response.json().catch(() => null)
      throw new Error(extractMessage(payload, 'Не удалось скачать изображение'))
    }
    const blob = await response.blob()
    const filename =
      filenameFromDisposition(response.headers.get('Content-Disposition')) ??
      `feedback-${feedbackId}-${itemId}.jpg`
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    link.click()
    URL.revokeObjectURL(url)
  },
}

export const feedbackApi = {
  create: (text, files = []) => {
    const form = new FormData()
    form.append('text', text)
    for (const file of files) {
      form.append('images', file)
    }
    return request('/feedback', { method: 'POST', form })
  },
}

export const shoppingApi = {
  planNeeds: (g,start,end) => request('/groups/' + g + '/purchase/plan-needs?' + new URLSearchParams({start,end})),
  versions: g => request('/groups/'+g+'/purchase/versions'),
  approve: (g,id,ids) => request('/groups/'+g+'/purchase/'+id+'/approve',
    {method:'POST',body:{pending_ids:ids}}),
  repeat: (g,id,v) => request('/groups/'+g+'/purchase/'+id+'/repeat/'+v,{method:'POST'}),
  revise: (groupId, id, quantity) => request('/groups/' + groupId + '/purchases/' + id,
    {method:'PATCH', body:{quantity}}),
  list: (groupId) => request(`/groups/${groupId}/purchases`),
  header: (groupId) => request(`/groups/${groupId}/purchase`),
  status: (groupId) => request(`/groups/${groupId}/purchase/status`),
  cancel: (groupId, id) => request(`/groups/${groupId}/purchase/${id}/cancel`, { method: 'POST' }),
  next: (groupId, id, pendingIds) =>
    request(`/groups/${groupId}/purchase/${id}/next`, {
      method: 'POST',
      body: { pending_ids: pendingIds },
    }),
  finish: (groupId, id, pendingIds) =>
    request(`/groups/${groupId}/purchase/${id}/finish`, {
      method: 'POST',
      body: { pending_ids: pendingIds },
    }),
  add: (groupId, payload) =>
    request(`/groups/${groupId}/purchases`, { method: 'POST', body: payload }),
  remove: (groupId, itemId) =>
    request(`/groups/${groupId}/purchases/${itemId}`, { method: 'DELETE' }),
  setPlanDate: (groupId, planDate) =>
    request(`/groups/${groupId}/purchase/plan`, {
      method: 'PATCH',
      body: { plan_date: planDate },
    }),
  checkout: (groupId, items, operationId) =>
    request(`/groups/${groupId}/purchase/checkout`, {
      method: 'POST', body: { items, operation_id: operationId || 'checkout_' + Math.min(...items.map(item => item.id)) },
    }),
}
export const mealsApi = {
  history: (g,start,end) => request('/groups/' + g + '/meals/history?' + new URLSearchParams({start,end})),
  catalog: g => request('/groups/' + g + '/meals/catalog'),
  schedule: (g, id, body) => request('/groups/' + g + '/meals/recipes/' + id + '/schedule', {method:'POST', body}),
  cook: (g, row, amounts, servings) => request('/groups/' + g + '/meals/' + row.id +
    '/consume?version=' + row.version, {method:'POST', body:{amounts, ...servings}}),
  reviews: g => request('/groups/' + g + '/meals/reviews'),
  review: (g, body) => request('/groups/' + g + '/meals/reviews', {method:'POST', body}),
  recipes: g => request('/groups/' + g + '/meals/recipes'),
  list: (g, start, end) => request('/groups/' + g + '/meals?start=' + start + '&end=' + end),
  save: (g, row, body) => request('/groups/' + g + '/meals' +
    (row.id ? '/' + row.id + '?version=' + row.version : ''),
    { method: row.id ? 'PUT' : 'POST', body }),
  cancel: (g, row) => request('/groups/' + g + '/meals/' + row.id +
    '/cancel?version=' + row.version, { method: 'POST' }),
}
