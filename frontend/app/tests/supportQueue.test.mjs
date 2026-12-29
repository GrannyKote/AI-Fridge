import assert from 'node:assert/strict'
import test from 'node:test'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { createServer } from 'vite'
import { localDeadline, queueQuery, supportApi, ticketPayload } from '../src/lib/supportQueue.js'

const ticket = {
  id: 52, version: 2, status: 'waiting', priority: 'urgent', assignee_id: 7,
  datetime_created: '2026-12-29T09:30:29Z', due_at: '2026-12-30T09:30:29.240Z',
  is_seen: true, overdue: true, answered: false, login: 'demo', text_preview: 'Пример…',
  feedback_text: 'Только в карточке', staff: [{ id: 7, admin_role: 'support' }, { id: 3, admin_role: 'owner' }],
}

test('Фильтры обзора, страницы, номер и версия обращения передаются без содержимого отзыва', async t => {
  for (const filter of ['open', 'overdue', 'unassigned', 'unanswered', 'urgent', 'mine', 'resolved']) {
    assert.deepEqual(queueQuery(new URLSearchParams({ filter, page: '2' })), { filter, page: 2 })
  }
  assert.deepEqual(queueQuery(new URLSearchParams('filter=toString&page=-3')), { filter: 'open', page: 1 })
  const fetch = t.mock.method(globalThis, 'fetch', async () => Response.json({}))
  const body = ticketPayload(ticket, { status: 'in_progress', priority: 'normal', assignee: '3',
    deadline: localDeadline(ticket.due_at) })
  await supportApi.list('overdue', 2)
  await supportApi.get(ticket.id)
  await supportApi.update(ticket.id, body)
  const [list, get, patch] = fetch.mock.calls.map(call => call.arguments)
  assert.equal(list[0], '/api/admin/support?filter=overdue&page=2')
  assert.equal(get[0], '/api/admin/support/52')
  assert.equal(patch[0], get[0])
  assert.equal(patch[1].method, 'PATCH')
  assert.deepEqual(JSON.parse(patch[1].body), { expected_version: 2, status: 'in_progress',
    priority: 'normal', assignee_id: 3, due_at: ticket.due_at })
})

test('Локальный срок переводится в UTC, пустой ответственный снимает назначение', () => {
  const local = '2026-12-30T21:34'
  const payload = ticketPayload(ticket, { status: 'resolved', priority: 'low', assignee: '', deadline: local })
  assert.equal(payload.assignee_id, null)
  assert.equal(payload.due_at, new Date(local).toISOString())
  assert.equal(localDeadline(payload.due_at), local)
})

test('В очереди только превью. Прочтение, решение и ответы показаны независимо', async () => {
  const vite = await createServer({
    configFile: false, appType: 'custom', cacheDir: join(tmpdir(), 'pd-support-queue-tests'),
    server: { middlewareMode: true, hmr: false, ws: false }, optimizeDeps: { noDiscovery: true, include: [] },
    oxc: { jsx: { runtime: 'automatic' } },
  })
  try {
    const { AuthContext } = await vite.ssrLoadModule('/src/auth/authContext.js')
    const { QueueItem, default: Page } = await vite.ssrLoadModule('/src/pages/AdminFeedbackPage.jsx')
    const { TicketEditor, ReplyHistory } = await vite.ssrLoadModule('/src/components/SupportTicket.jsx')
    const render = child => renderToStaticMarkup(
      h(MemoryRouter, { initialEntries: ['/admin/feedback?filter=overdue'] },
        h(AuthContext.Provider, { value: { user: { id: 7, login: 'test', admin_role: 'support', is_admin: true } } },
          child)))
    assert.match(render(h(Page)), /value="overdue" selected=""/)
    const card = render(h(QueueItem, { item: ticket }))
    for (const part of ['№ 52', 'Пример…', 'Ждём пользователя', 'Срочный приоритет',
      'Сотрудник № 7', 'Без ответа', 'Просрочено']) assert.ok(card.includes(part), part)
    assert.doesNotMatch(card, /Только в карточке|Не прочитано|Решено/)
    const edit = render(h(TicketEditor, { detail: ticket }))
    assert.match(edit, /Поддержка № 7 · Вы/)
    assert.match(edit, /Владелец № 3/)
    assert.match(edit, /type="datetime-local"/)
    assert.match(edit, /type="submit"[^>]*disabled/)
    const reply = { id: 90, actor_id: 7, header: 'Ответ', body: 'Проверили', datetime_created: ticket.due_at }
    const history = render(h(ReplyHistory, { replies: [reply, { ...reply, id: 91, datetime_seen: ticket.due_at }] }))
    assert.match(history, /История ответов · 2/)
    assert.match(history, /Проверили/)
    assert.match(history, /Пользователь ещё не прочитал/)
    assert.match(history, /Прочитано /)
  } finally {
    await vite.close()
  }
})
