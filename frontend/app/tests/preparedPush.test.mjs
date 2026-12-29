import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import { runInNewContext } from 'node:vm'
import { disablePush, enablePush, leavePushProfile, pushStatus } from '../src/lib/preparedPush.js'

const user = {id:2, login:'example', token:'old', groups:[{id:3, data_mode:'real'}]}
const other = {...user, token:'next', groups:[{id:4, data_mode:'real'}]}
const binding = 'a'.repeat(32)
const endpoint = 'https://example.invalid/test-only'
const keys = {auth:'example', p256dh:'example'}
const key = Buffer.from([4,...Array(64).fill(0)]).toString('base64url')

function device(t) {
  const d = {current:user, enabled:true, subscribed:false, calls:[], prompts:0, shown:[], opened:[]}
  const cache = {
    async put(path, response) { d.marker = await response.json() },
    async match() { return d.marker && Response.json(d.marker) },
    async delete() { d.marker = null },
  }
  const subscription = {
    endpoint,
    toJSON:() => ({endpoint, keys, expirationTime:1}),
    async unsubscribe() { d.subscribed = false; return true },
  }
  const registration = {
    active:{postMessage(data, [port]) { port.postMessage('prepared-push:v1'); port.close() }},
    pushManager:{
      async getSubscription() { return d.subscribed ? subscription : null },
      async subscribe(options) {
        assert.equal(options.userVisibleOnly, true)
        assert.equal(options.applicationServerKey.length, 65)
        d.subscribed = true
        return subscription
      },
    },
    async showNotification(title, options) { d.shown.push({title, ...options}) },
    async getNotifications() { return d.shown.map(() => ({close:() => { d.closed = true }})) },
  }
  const mocks = {
    localStorage:{getItem:() => JSON.stringify(d.current)},
    isSecureContext:true, PushManager:class {},
    Notification:{permission:'default', async requestPermission() {
      d.prompts++
      this.permission = d.answer ?? 'granted'
      return this.permission
    }},
    navigator:{serviceWorker:{getRegistration:async () => registration}},
    caches:{open:async () => cache},
    fetch:async (path, options) => {
      d.calls.push({path, ...options})
      if (path.endsWith('/push')) return Response.json({enabled:d.enabled, public_key:key})
      if (path.endsWith('/unsubscribe')) return Response.json({subscribed:false}, {status:d.offline ? 503 : 200})
      if (path.endsWith('/subscribe') && d.conflict) return Response.json({}, {status:409})
      if (path.endsWith('/subscribe') && d.switch) d.current = other
      return Response.json({subscribed:true, binding_id:d.binding ?? binding})
    },
  }
  for (const [name, value] of Object.entries(mocks)) {
    const saved = Object.getOwnPropertyDescriptor(globalThis, name)
    Object.defineProperty(globalThis, name, {value, configurable:true})
    t.after(() => {
      if (saved) Object.defineProperty(globalThis, name, saved)
      else delete globalThis[name]
    })
  }
  const listeners = {}
  d.worker = {registration, caches:mocks.caches,
    clients:{openWindow:async path => d.opened.push(path)},
    addEventListener:(name, fn) => { listeners[name] = fn },
  }
  d.fire = async (name, fields) => {
    let result
    listeners[name]({...fields, waitUntil:task => { result = task }})
    await result
  }
  return d
}

test('Проверка доступности не запрашивает разрешений. Без допуска, при отказе и в демо нет подписки', async t => {
  const d = device(t)
  Object.defineProperty(globalThis, 'isSecureContext', {value:false, configurable:true})
  assert.match((await pushStatus(user)).message, /HTTPS/)
  Object.defineProperty(globalThis, 'isSecureContext', {value:true, configurable:true})
  assert.equal((await pushStatus({...user, groups:[{id:3,data_mode:'demo'}]})).key, undefined)
  assert.equal(d.calls.length, 0)
  d.enabled = false
  assert.equal((await pushStatus(user)).key, undefined)
  d.enabled = true
  const status = await pushStatus(user)
  assert.equal(d.prompts, 0)
  d.answer = 'denied'
  await assert.rejects(enablePush(user, status), /запрещены/)
  assert.equal(d.prompts, 1)
  assert.equal(d.calls.some(call => call.method === 'POST'), false)
  assert.equal((await pushStatus(user)).key, undefined)
})

test('Подписка передаёт только нужные поля, отзыв работает и при выключенном сервисе', async t => {
  const d = device(t)
  await enablePush(user, await pushStatus(user))
  assert.equal(d.prompts, 1)
  assert.deepEqual(JSON.parse(d.calls.at(-1).body), {accepted:true,endpoint,keys})
  assert.doesNotMatch(JSON.stringify(d.marker), /old|example\.invalid/)
  assert.match((await pushStatus(user)).message, /активна/)
  d.binding = 'b'.repeat(32)
  assert.match((await pushStatus(user)).message, /не подтверждена/)
  d.enabled = false
  assert.equal((await pushStatus(user)).local, true)
  await disablePush(user)
  assert.equal(d.subscribed, false)
  assert.equal(d.marker, null)
  assert.equal(d.calls.at(-1).path, '/api/groups/3/push/unsubscribe')
})

test('Не выдаём чужой endpoint другой семье и не переназначаем его', async t => {
  const d = device(t)
  await enablePush(user, await pushStatus(user))
  d.current = other
  const count = d.calls.length
  const status = await pushStatus(other)
  assert.match(status.message, /другая подписка/)
  await assert.rejects(enablePush(other, status))
  await disablePush(other)
  assert.equal(d.calls.length, count)
  assert.equal(d.subscribed, false)
})

test('Смена семьи во время подписки компенсируется отзывом по исходному профилю', async t => {
  const d = device(t)
  d.switch = true
  await assert.rejects(enablePush(user, await pushStatus(user)))
  assert.equal(d.subscribed, false)
  assert.equal(d.marker, null)
  assert.equal(d.calls.at(-1).headers.Authorization, 'Bearer old')
  assert.equal(d.calls.at(-1).path, '/api/groups/3/push/unsubscribe')
})

test('При конфликте привязки удаляем подписку браузера, не отзывая её от имени чужого профиля', async t => {
  const d = device(t)
  d.conflict = true
  await assert.rejects(enablePush(user, await pushStatus(user)), /не активирована/)
  assert.equal(d.subscribed, false)
  assert.equal(d.marker, null)
  assert.equal(d.calls.at(-1).path, '/api/groups/3/push/subscribe')
})

test('При сбое сервера локальная подписка снимается без ложного подтверждения удаления', async t => {
  const d = device(t)
  await enablePush(user, await pushStatus(user))
  d.offline = true
  await assert.rejects(disablePush(user), /не подтвердил/)
  assert.equal(d.subscribed, false)
  assert.equal(d.marker, null)
})

test('Обработчик игнорирует чужие данные, использует постоянный текст и маршрут, выход блокирует старый push', async t => {
  const d = device(t)
  const code = await readFile(new URL('../public/prepared-push.js', import.meta.url), 'utf8')
  runInNewContext(code, {self:d.worker})
  await enablePush(user, await pushStatus(user))
  const push = id => d.fire('push', {data:{json:() => ({binding_id:id, tag:'prepared-expiry',
    title:'личное', body:'личное', url:'https://example.invalid'})}})
  await push('b'.repeat(32))
  await d.fire('push', {data:{json:() => { throw new Error() }}})
  assert.equal(d.shown.length, 0)
  await push(binding)
  assert.equal(d.shown.length, 1)
  assert.doesNotMatch(JSON.stringify(d.shown), /личное|example\.invalid|Bearer/)
  const click = () => d.fire('notificationclick', {notification:{...d.shown[0], close() {}}})
  await click()
  assert.deepEqual(d.opened, ['/menu?ready=1'])
  leavePushProfile(user, user)
  assert.ok(d.marker)
  const done = leavePushProfile(user)
  d.current = null
  await done
  assert.equal(d.subscribed, false)
  assert.equal(d.closed, true)
  assert.equal(d.calls.at(-1).keepalive, true)
  await push(binding)
  await click()
  assert.equal(d.shown.length, 1)
  assert.equal(d.opened.length, 1)
})

test('Закрытый запрос разрешения не создаёт подписку; проверка статуса не повторяет запрос', async t => {
  const d = device(t)
  d.answer = 'default'
  await assert.rejects(enablePush(user, await pushStatus(user)), /Разрешение не дано/)
  assert.ok((await pushStatus(user)).key)
  assert.equal(d.prompts, 1)
  assert.equal(d.subscribed, false)
  assert.equal(d.calls.some(call => call.method === 'POST'), false)
})

test('Старый обработчик не даёт включить уведомления до обновления приложения', async t => {
  const d = device(t)
  d.worker.registration.active.postMessage = (_, [port]) => {
    port.postMessage('prepared-push:v0')
    port.close()
  }
  const status = await pushStatus(user)
  assert.match(status.message, /Обновите приложение/)
  await assert.rejects(enablePush(user, status))
  assert.equal(d.prompts, 0)
  assert.equal(d.calls.length, 0)
})

test('Смена семьи после подписки: старый push и клик игнорируются даже после новой привязки', async t => {
  const d = device(t)
  runInNewContext(await readFile(new URL('../public/prepared-push.js', import.meta.url), 'utf8'), {self:d.worker})
  const push = id => d.fire('push', {data:{json:() => ({tag:'prepared-expiry', binding_id:id})}})
  await enablePush(user, await pushStatus(user))
  await push(binding)
  const old = d.shown[0]
  d.current = other
  await leavePushProfile(user, other)
  assert.equal(d.closed, true)
  assert.equal(d.marker, null)
  assert.equal(d.subscribed, false)
  assert.equal(d.calls.at(-1).path, '/api/groups/3/push/unsubscribe')
  assert.ok((await pushStatus(other)).key)
  assert.equal(d.subscribed, false)
  d.binding = 'b'.repeat(32)
  await enablePush(other, await pushStatus(other))
  await push(binding)
  await d.fire('notificationclick', {notification:{...old, close() {}}})
  assert.equal(d.shown.length, 1)
  assert.deepEqual(d.opened, [])
  await push(d.binding)
  assert.equal(d.shown.length, 2)
  assert.equal(d.shown[1].data.binding, d.binding)
})

test('После отключения без ответа API старое сообщение не показывается и не открывает календарь', async t => {
  const d = device(t)
  runInNewContext(await readFile(new URL('../public/prepared-push.js', import.meta.url), 'utf8'), {self:d.worker})
  await enablePush(user, await pushStatus(user))
  const message = {tag:'prepared-expiry', binding_id:binding}
  d.offline = true
  await assert.rejects(disablePush(user), /не подтвердил/)
  await d.fire('push', {data:{json:() => message}})
  await d.fire('notificationclick', {notification:{tag:message.tag, data:{binding}, close() {}}})
  assert.deepEqual(d.shown, [])
  assert.deepEqual(d.opened, [])
})
