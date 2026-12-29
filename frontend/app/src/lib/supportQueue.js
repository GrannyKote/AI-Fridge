import { request } from '../api/client.js'

export const statuses = {
  new: 'Новое', in_progress: 'В работе', waiting: 'Ждём пользователя', resolved: 'Решено',
}
export const priorities = {
  low: 'Низкий', normal: 'Обычный', high: 'Высокий', urgent: 'Срочный',
}
export const filters = {
  open: 'Все нерешённые', mine: 'Назначены мне', overdue: 'Просроченные',
  unanswered: 'Без ответа', unassigned: 'Без ответственного', urgent: 'Срочные',
  new: 'Новые', in_progress: 'В работе', waiting: 'Ждём пользователя', resolved: 'Решённые',
  all: 'Все обращения',
}

export function queueQuery(params) {
  const filter = params.get('filter')
  const page = Number(params.get('page'))
  return {
    filter: Object.hasOwn(filters, filter) ? filter : 'open',
    page: Number.isInteger(page) && page > 0 && page <= 1000000 ? page : 1,
  }
}

const formatter = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'short' })
export function supportTime(value) {
  return formatter.format(new Date(value))
}

// datetime-local использует зону устройства. Если поле не меняли, сохраняем секунды исходного срока.
export function localDeadline(value) {
  const date = new Date(value)
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
}

export function ticketPayload(detail, fields) {
  return {
    expected_version: detail.version,
    status: fields.status,
    priority: fields.priority,
    assignee_id: fields.assignee ? Number(fields.assignee) : null,
    due_at: fields.deadline === localDeadline(detail.due_at)
      ? detail.due_at : new Date(fields.deadline).toISOString(),
  }
}

export const supportApi = {
  list: (filter, page, signal) =>
    request('/admin/support?' + new URLSearchParams({ filter, page }), { signal }),
  get: (id, signal) => request('/admin/support/' + id, { signal }),
  update: (id, body) => request('/admin/support/' + id, { method: 'PATCH', body }),
}
