import { request } from './client.js'

export function validGroupId(id) {
  return /^[1-9]\d*$/.test(id) && Number(id) <= 2147483647
}

export async function loadReceipts(id, signal, publish) {
  if (!validGroupId(id) || signal.aborted) return
  try {
    const { history, documents } = await request('/admin/pilot/receipts/' + id, { signal })
    if (!Array.isArray(history) || !Array.isArray(documents)) throw new Error()
    if (!signal.aborted) publish({ history, documents })
  } catch (err) {
    if (!signal.aborted) publish({ error: err.status === 404
      ? 'Журнал этой группы недоступен.'
      : 'Не удалось загрузить журнал. Попробуйте обновить его.' })
  }
}
