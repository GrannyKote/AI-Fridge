// Подключается Workbox в существующий service worker. Никаких переходов по URL из push.
(() => {
  const tag = 'prepared-expiry'
  async function current(binding) {
    if (typeof binding !== 'string' || !/^[a-f0-9]{32}$/.test(binding)) return false
    const cache = await self.caches.open('pd-prepared-push-v1')
    const response = await cache.match('/.prepared-binding')
    return Boolean(response && (await response.json()).binding === binding)
  }

  self.addEventListener('message', event => {
    if (event.data?.type === 'prepared-push:check') event.ports[0]?.postMessage('prepared-push:v1')
  })
  self.addEventListener('push', event => {
    let message
    try { message = event.data?.json() } catch { return }
    if (message?.tag !== tag) return
    const binding = message.binding_id
    event.waitUntil((async () => {
      if (!await current(binding)) return
      await self.registration.showNotification('ПродуктыДома', {
        body:'Проверьте сроки хранения готовых блюд.',
        icon:'/pwa-192x192.png', tag, data:{binding},
      })
    })())
  })
  self.addEventListener('notificationclick', event => {
    if (event.notification.tag !== tag) return
    event.notification.close()
    event.waitUntil((async () => {
      if (await current(event.notification.data?.binding))
        await self.clients.openWindow('/menu?ready=1')
    })())
  })
})()
