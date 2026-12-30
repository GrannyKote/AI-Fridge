import assert from 'node:assert/strict'
import test from 'node:test'
import { join } from 'node:path'
import { tmpdir } from 'node:os'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { createServer } from 'vite'
import { adminRoutes, roleReasons } from '../src/auth/adminAccess.js'
import { guestDestination } from '../src/auth/registration.js'
import { adminAuditApi, adminUsersApi } from '../src/api/client.js'

const owner = { id: 7, is_admin: true, admin_role: 'owner', login: 'test-owner' }
const roles = {
  owner: ['/admin/overview', '/admin/feedback', '/admin/pilot', '/admin/analytics', '/admin/products',
    '/admin/dishes', '/admin/receipts', '/admin/news', '/admin/health', '/admin/users', '/admin/audit'],
  support: ['/admin/feedback'],
  analyst: ['/admin/pilot', '/admin/analytics'],
  editor: ['/admin/products', '/admin/dishes'],
  operator: ['/admin/health'],
}

test('Вход, регистрация и приглашение ведут в первый разрешённый раздел', () => {
  for (const [role, routes] of Object.entries(roles)) {
    const user = { ...owner, admin_role: role }
    assert.deepEqual(adminRoutes(user), routes)
    for (const pathname of ['/login', '/register', '/start']) {
      assert.equal(guestDestination(user, 'invite', { pathname }), routes[0])
    }
  }
  for (const role of [undefined, null, 'viewer', '__proto__', ['owner']]) {
    const user = { ...owner, admin_role: role }
    assert.deepEqual(adminRoutes(user), [])
    assert.equal(guestDestination(user, 'invite', { pathname: '/login' }), '/login')
  }
  assert.deepEqual(adminRoutes({ ...owner, is_admin: false }), [])
  assert.deepEqual(adminRoutes({ is_admin: true, admin_role: 'owner' }), [])
  assert.deepEqual(adminRoutes(null), [])
})

test('Клиент передаёт прежнюю роль, явный null при отзыве и курсор журнала', async t => {
  const fetch = t.mock.method(globalThis, 'fetch', async () => Response.json({}))
  await adminUsersApi.changeRole(19, 'support', null, 'appointment')
  await adminUsersApi.changeRole(19, null, 'support', 'departure')
  await adminAuditApi.list()
  await adminAuditApi.list(72)
  await adminUsersApi.list(undefined, ' test&user ', 20)
  const calls = fetch.mock.calls.map(call => call.arguments)
  assert.equal(calls[0][0], '/api/admin/users/19/role')
  assert.equal(calls[0][1].method, 'PATCH')
  assert.deepEqual(JSON.parse(calls[0][1].body),
    { admin_role: 'support', expected_role: null, reason: 'appointment' })
  assert.deepEqual(JSON.parse(calls[1][1].body),
    { admin_role: null, expected_role: 'support', reason: 'departure' })
  assert.equal(calls[2][0], '/api/admin/audit?limit=30')
  assert.equal(calls[3][0], '/api/admin/audit?limit=30&before_id=72')
  assert.equal(calls[4][0], '/api/admin/users?q=test%26user&limit=21&offset=20')
  assert.equal(adminUsersApi.setPassword, undefined)
})

test('Закрытые разделы не рендерятся, меню совпадает с правами, журнал не выводит свободный текст', async () => {
  const vite = await createServer({
    configFile: false, appType: 'custom', cacheDir: join(tmpdir(), 'pd-admin-access-tests'),
    server: { middlewareMode: true, hmr: false, ws: false }, optimizeDeps: { noDiscovery: true, include: [] },
    oxc: { jsx: { runtime: 'automatic' } },
  })
  try {
    const { AuthContext } = await vite.ssrLoadModule('/src/auth/authContext.js')
    const { RequireAdmin, RequireGuest, RequireUser } = await vite.ssrLoadModule('/src/auth/RouteGuards.jsx')
    const { AdminShell } = await vite.ssrLoadModule('/src/components/AdminShell.jsx')
    const { UserRow } = await vite.ssrLoadModule('/src/pages/AdminUsersPage.jsx')
    const { AdminUserRoleDialog } = await vite.ssrLoadModule('/src/components/AdminUserRoleDialog.jsx')
    const { AuditEntry } = await vite.ssrLoadModule('/src/pages/AdminAuditPage.jsx')
    const { default: Pilot } = await vite.ssrLoadModule('/src/pages/AdminPilotPage.jsx')
    const render = (user, path, children) => renderToStaticMarkup(
      h(MemoryRouter, { initialEntries: [path] }, h(AuthContext.Provider, {
        value: { user, isAuthenticated: !!user, isAdmin: !!user?.is_admin },
      }, children)))

    for (const [role, routes] of Object.entries(roles)) {
      const user = { ...owner, admin_role: role }
      assert.equal(render(user, '/', h(RequireUser, null, 'Семья')), '')
      const nav = render(user, routes[0], h(AdminShell, { title: 'Проверка' }))
      assert.deepEqual([...nav.matchAll(/href="(\/admin\/\w+)"/g)].map(match => match[1]), routes)
      assert.equal(nav.match(/<h1/g).length, 1)
      for (const path of roles.owner) {
        const view = render(user, path, h(RequireAdmin, null, 'Служебные данные'))
        assert.equal(view.includes('Служебные данные'), routes.includes(path))
      }
    }
    const legacy = { id: 7, is_admin: true }
    for (const user of [null, legacy, { ...owner, is_admin: false }]) {
      assert.equal(render(user, '/admin/users', h(RequireAdmin, null, 'Данные')), '')
    }
    assert.match(render(legacy, '/login', h(RequireGuest, null, 'Вход')), /Войти заново/)
    assert.match(render({ ...owner, admin_role: 'analyst' }, '/admin/pilot', h(Pilot)), /менее 5 семей/)
    assert.doesNotMatch(render(owner, '/admin/pilot', h(Pilot)), /менее 5 семей/)
    assert.doesNotMatch(renderToStaticMarkup(h(UserRow, { item: owner, currentId: owner.id })), /button/)
    const target = { id: 19, login: 'test-user', admin_role: null }
    assert.match(renderToStaticMarkup(h(UserRow, { item: target, currentId: owner.id })), /Назначить роль/)
    const modal = renderToStaticMarkup(h(AdminUserRoleDialog, { user: owner }))
    assert.match(modal, /Отозвать роль/)
    assert.match(modal, /type="submit" disabled/)
    assert.doesNotMatch(modal, /textarea|type="text"/)
    for (const code of Object.keys(roleReasons)) assert.ok(modal.includes(`value="${code}"`))

    const item = { created_at: '2026-12-29T12:14:00Z', actor_id: 7, actor_role: 'owner',
      action: 'change_role', object_type: 'user', object_id: 19, old_role: 'support', new_role: null,
      status_code: 200, result: 'success', reason: 'departure', text: 'secret', login: 'secret' }
    const entry = renderToStaticMarkup(h(AuditEntry, { item }))
    for (const value of ['№ 7 · Владелец', 'Пользователь № 19', 'Поддержка → Без роли',
      'Прекращение работы', 'Успешно · 200']) assert.ok(entry.includes(value), value)
    assert.doesNotMatch(entry, /secret|change_role|departure/)
    const denied = renderToStaticMarkup(h(AuditEntry, { item: { ...item, action: 'get_feedback',
      reason: 'access_denied', result: 'denied', status_code: 403, object_type: 'feedback' } }))
    assert.match(denied, /Отказано · 403/)
    assert.match(denied, /Недостаточно прав/)
    assert.doesNotMatch(denied, /secret|Поддержка/)
  } finally {
    await vite.close()
  }
})
