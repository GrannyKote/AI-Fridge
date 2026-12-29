import { useCallback, useEffect, useRef, useState } from 'react'
import { pantryApi, request, shoppingApi } from '../api/client.js'
import { readSession } from '../auth/sessionStore.js'
import { notifyPurchaseChanged, usePurchaseChanged } from './purchaseEvents.js'
import { cachedList, deliver, describeUpdate, listScope, manualEntry, pendingList,
  removeChange, saveList, storeChange } from './listSync.js'

function local() {
  try { return window.localStorage } catch { return null }
}

function currentScope() {
  const session = readSession()
  return session && listScope(session, session.groups?.[0]?.id)
}

export function useListSync(user, groupId) {
  const scope = listScope(user, groupId)
  const base = '/groups/' + groupId + '/purchase/'
  const [data, setData] = useState(() => cachedList(local(), scope, user.id, groupId))
  const [offline, setOffline] = useState(true)
  const [error, setError] = useState('')
  const [warning, setWarning] = useState('')
  const [notice, setNotice] = useState('')
  const [pending, setPending] = useState([])
  const [issue, setIssue] = useState('')
  const [sending, setSending] = useState(false)
  const busy = useRef(false)
  const latest = useRef(data)
  const sequence = useRef(0)
  const loading = useRef(false)
  const refreshQueue = useCallback(() => {
    try { setPending(pendingList(local(), scope)) }
    catch { setWarning('Не удалось прочитать очередь на этом устройстве.') }
  }, [scope])

  const load = useCallback(async (background = false) => {
    if (background && loading.current) return
    const run = ++sequence.current
    loading.current = true
    try {
      if (!scope || currentScope() !== scope) {
        throw Object.assign(new Error('Аккаунт изменился. Перезагрузите страницу.'), {status:403})
      }
      if (!navigator.onLine) throw new Error('Нет связи')
      const cached = latest.current
      const [snapshot, versions, categories, units] = await Promise.all([
        request(base + 'sync'), shoppingApi.versions(groupId).catch(() => null),
        background && cached?.categories.length ? cached.categories : pantryApi.categories(),
        background && cached?.units.length ? cached.units : pantryApi.units(),
      ])
      if (run !== sequence.current) return
      if (snapshot?.actor_id !== user.id || snapshot?.group_id !== groupId || currentScope() !== scope) {
        throw Object.assign(new Error('Нет доступа к списку. Перезагрузите страницу.'), {status:403})
      }
      const next = {...snapshot, versions, categories, units, savedAt:Date.now()}
      const message = describeUpdate(cached, next)
      if (message) setNotice(message)
      latest.current = next
      setData(next)
      setOffline(false)
      setError('')
      if (!saveList(local(), scope, next)) setWarning('Копия списка не сохранена на устройстве.')
    } catch (err) {
      if (run !== sequence.current) return
      if ([401,403].includes(err.status)) {
        latest.current = null
        setData(null)
        saveList(local(), scope, null)
      }
      setOffline(true)
      setError(err.message)
    } finally {
      if (run === sequence.current) loading.current = false
    }
  }, [base, scope, groupId, user.id])

  useEffect(() => {
    if (offline || !scope) return
    let controller
    async function subscribe(signal) {
      while (!signal.aborted && currentScope() === scope) {
        try {
          const result = await request(base+'watch', {signal})
          if (signal.aborted || typeof result?.changed !== 'boolean') return
          if (result.changed) await load()
        } catch {
          // Если прокси не поддерживает ожидание, остаётся периодическая сверка.
          return
        }
      }
    }
    function visibility() {
      controller?.abort()
      if (document.hidden) return
      controller = new AbortController()
      subscribe(controller.signal)
    }
    visibility()
    document.addEventListener('visibilitychange', visibility)
    return () => {
      document.removeEventListener('visibilitychange', visibility)
      controller?.abort()
    }
  }, [offline, scope, base, load])

  useEffect(() => {
    refreshQueue()
    load()
    function refresh() { if (!document.hidden) load(true) }
    function disconnect() { ++sequence.current; loading.current = false; setOffline(true) }
    function storage() { refreshQueue() }
    const interval = setInterval(refresh, 8000)
    const listeners = [[document,'visibilitychange',refresh], [window,'focus',refresh],
      [window,'online',refresh], [window,'offline',disconnect], [window,'storage',storage]]
    listeners.forEach(([el,event,fn]) => el.addEventListener(event, fn))
    return () => {
      disconnect()
      clearInterval(interval)
      listeners.forEach(([el,event,fn]) => el.removeEventListener(event, fn))
    }
  }, [load, refreshQueue])
  usePurchaseChanged(useCallback(() => load(), [load]))

  async function sync(entries) {
    if (busy.current) return
    busy.current = true
    setSending(true)
    setIssue('')
    try {
      await deliver(local(), scope, entries, body => {
        if (currentScope() !== scope || body.actor_id !== user.id)
          throw new Error('Аккаунт или семья изменились. Обновите страницу.')
        return request(base + 'manual', {method:'POST', body})
      })
    } catch (err) {
      if (!err.status) setOffline(true)
      const prefix = err.status === 409 ? 'Конфликт. ' : 'Не отправлено. '
      setIssue(prefix + err.message + ' Проверьте список и очередь перед повтором.')
    } finally {
      busy.current = false
      setSending(false)
      refreshQueue()
      notifyPurchaseChanged()
    }
  }

  async function change(purchase, action, fields, label, item) {
    if (busy.current) throw new Error('Дождитесь синхронизации')
    if (currentScope() !== scope) throw new Error('Семья изменилась. Обновите страницу.')
    const entry = manualEntry(user.id, purchase, action, fields, label)
    if (item) entry.target = {name:item.name, unit:item.unit}
    let queue
    try {
      queue = pendingList(local(), scope)
      storeChange(local(), scope, entry)
    } catch {
      throw new Error('Правка не сохранена. Проверьте доступ к памяти устройства.')
    }
    refreshQueue()
    if (!offline && navigator.onLine && !queue.length) await sync([entry])
  }

  function discard(entry) {
    if (busy.current || !window.confirm('Убрать правку с этого устройства? Уже принятые сервером изменения останутся.')) return
    try {
      removeChange(local(), scope, entry)
      setIssue('')
      refreshQueue()
    } catch { setIssue('Не удалось убрать правку с устройства.') }
  }

  return {data, error, warning, notice, pending, issue, offline, sending, change, discard,
    load, sync:() => sync(pending), clearNotice:() => setNotice('')}
}
