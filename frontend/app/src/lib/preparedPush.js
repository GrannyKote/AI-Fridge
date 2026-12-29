import { readSession } from '../auth/sessionStore.js'

const cacheName = 'pd-prepared-push-v1'
const entry = '/.prepared-binding'
const api = import.meta.env?.VITE_API_URL ?? '/api'
const unavailable = 'Уведомления недоступны. Проверьте HTTPS, поддержку браузера и установку приложения на главный экран.'
const denied = 'Уведомления запрещены. Разрешение можно изменить в настройках сайта или устройства.'
const notReady = 'Фоновый обработчик ещё не готов. Обновите приложение и повторите проверку.'

function owner(user) {
  const group = user?.groups?.[0]
  return !user?.is_admin && user?.id && group?.data_mode === 'real' && group.id
    ? user.id + ':' + group.id : null
}

function checkUser(user) {
  const current = readSession()
  if (!owner(user) || owner(current) !== owner(user) || user.token !== current.token)
    throw new Error('Профиль изменился. Откройте настройки заново.')
}

// При выходе не читаем новый токен для отзыва старой подписки. Нет очереди и повторов.
async function call(user, action = '', body) {
  const path = api + '/groups/' + user.groups[0].id + '/push' + action
  const response = await fetch(path, {
    method:body ? 'POST' : 'GET', cache:'no-store', redirect:'error',
    headers:{Authorization:'Bearer ' + user.token, ...(body && {'Content-Type':'application/json'})},
    body:body && JSON.stringify(body), keepalive:action === '/unsubscribe',
    signal:AbortSignal.timeout(9000),
  })
  if (!response.ok) throw Object.assign(new Error('Сервис уведомлений не подтвердил действие.'), {status:response.status})
  return response.json()
}

async function marker(cache) {
  const response = await cache.match(entry)
  return response ? response.json() : null
}

async function fingerprint(subscription) {
  const bytes = new TextEncoder().encode(subscription.endpoint)
  const hash = await crypto.subtle.digest('SHA-256', bytes)
  return btoa(String.fromCharCode(...new Uint8Array(hash)))
}

function locked(task) {
  return navigator.locks?.request ? navigator.locks.request(cacheName, task) : task()
}

function workerReady(worker) {
  return new Promise(resolve => {
    const channel = new MessageChannel()
    const finish = ok => {
      clearTimeout(timer)
      channel.port1.close()
      resolve(ok)
    }
    const timer = setTimeout(() => finish(false), 2500)
    channel.port1.onmessage = e => finish(e.data === 'prepared-push:v1')
    try { worker.postMessage({type:'prepared-push:check'}, [channel.port2]) }
    catch { finish(false) }
  })
}

function applicationKey(value) {
  const base64 = value.replace(/-/g, '+').replace(/_/g, '/')
  const key = Uint8Array.from(atob(base64), char => char.charCodeAt(0))
  if (key.length !== 65 || key[0] !== 4) throw new Error('Не удалось проверить конфигурацию сервера.')
  return key
}

export async function pushStatus(user) {
  if (!owner(user)) return {message:'Для этого профиля фоновые уведомления недоступны.'}
  if (!globalThis.isSecureContext || !navigator.serviceWorker || !globalThis.Notification ||
      !globalThis.PushManager || !globalThis.caches || !globalThis.crypto?.subtle ||
      !globalThis.AbortSignal?.timeout) return {message:unavailable}
  checkUser(user)
  const registration = await navigator.serviceWorker.getRegistration()
  if (!registration?.active || !registration.pushManager) return {message:notReady}
  const subscription = await registration.pushManager.getSubscription()
  const local = Boolean(subscription)
  try {
    const saved = await marker(await caches.open(cacheName))
    if (local && (saved?.owner !== owner(user) || saved.hash !== await fingerprint(subscription))) {
      return {local, message:'Найдена другая подписка браузера. Сначала отключите её на этом устройстве.'}
    }
    if (Notification.permission === 'denied') return {local, message:denied}
    if (!await workerReady(registration.active)) return {local, message:notReady}
    const config = await call(user)
    if (!config.enabled || !config.public_key)
      return {local, message:'Для этого профиля отправка сейчас недоступна.'}
    const key = applicationKey(config.public_key)
    if (!local) return {key, registration, message:'Уведомления выключены.'}
    const state = await call(user, '/status', {endpoint:subscription.endpoint})
    if (!state.subscribed || !saved.binding || state.binding_id !== saved.binding ||
        Notification.permission !== 'granted')
      return {local, message:'Подписка не подтверждена. Отключите её и включите заново.'}
    return {local, message:'Подписка на этом устройстве активна.'}
  } catch {
    return {local, message:'Не удалось проверить подписку. Попробуйте ещё раз.'}
  }
}

async function revoke(user, subscription, remote) {
  const results = await Promise.allSettled([
    subscription.unsubscribe(),
    remote ? call(user, '/unsubscribe', {endpoint:subscription.endpoint}) : null,
  ])
  if (results[0].status !== 'fulfilled' || results[0].value !== true)
    throw new Error('Браузер не подтвердил отключение. Проверьте разрешения сайта.')
  if (remote && results[1].value?.subscribed !== false)
    throw new Error('На устройстве отключено. Сервер не подтвердил удаление подписки.')
}

export async function enablePush(user, status) {
  checkUser(user)
  const {key, registration} = status
  if (!key || !registration || status.local) throw new Error(notReady)
  // Запрашиваем разрешение только здесь, непосредственно в обработчике кнопки.
  const permission = Notification.permission === 'default'
    ? await Notification.requestPermission() : Notification.permission
  if (permission !== 'granted') throw new Error(permission === 'denied' ? denied : 'Разрешение не дано.')
  return locked(async () => {
    checkUser(user)
    const cache = await caches.open(cacheName)
    if (await registration.pushManager.getSubscription())
      throw new Error('В браузере уже есть подписка. Проверьте статус.')
    const subscription = await registration.pushManager.subscribe({userVisibleOnly:true, applicationServerKey:key})
    let sent = false
    try {
      const {endpoint, keys} = subscription.toJSON()
      if (!endpoint || !keys?.p256dh || !keys?.auth) throw new Error()
      const hash = await fingerprint(subscription)
      checkUser(user)
      sent = true
      const result = await call(user, '/subscribe', {
        accepted:true, endpoint, keys:{p256dh:keys.p256dh, auth:keys.auth},
      })
      if (!result.subscribed || !/^[a-f0-9]{32}$/.test(result.binding_id)) throw new Error()
      checkUser(user)
      await cache.put(entry, new Response(JSON.stringify({owner:owner(user), hash, binding:result.binding_id})))
      checkUser(user)
    } catch (error) {
      await cache.delete(entry).catch(() => {})
      await revoke(user, subscription, sent && error?.status !== 409)
      throw new Error('Подписка не активирована. Проверьте доступ и попробуйте ещё раз.')
    }
  })
}

export function disablePush(user, leaving = false) {
  return locked(async () => {
    if (!leaving) checkUser(user)
    const cache = await caches.open(cacheName)
    const saved = await marker(cache)
    if (leaving && saved?.owner !== owner(user)) return
    await cache.delete(entry)
    const registration = await navigator.serviceWorker.getRegistration()
    if (!registration) return
    const notices = await registration.getNotifications?.({tag:'prepared-expiry'}).catch(() => [])
    notices?.forEach(notification => notification.close())
    const subscription = await registration.pushManager?.getSubscription()
    if (subscription) await revoke(user, subscription,
      saved?.owner === owner(user) && saved.hash === await fingerprint(subscription))
  })
}

export function leavePushProfile(previous, next) {
  if (!owner(previous) || owner(previous) === owner(next)) return
  // Выход из аккаунта не должен зависеть от доступности сети или браузерных разрешений.
  try {
    if (globalThis.caches && navigator.serviceWorker)
      return disablePush(previous, true).catch(() => {})
  } catch { /* Браузер может полностью запретить доступ к хранилищу. */ }
}
