import assert from 'node:assert/strict'
import test from 'node:test'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

test('Мониторинг разделяет задачи, настройки и приём push, скрывает произвольные поля', async () => {
  const vite = await createServer({
    configFile: false, appType: 'custom', cacheDir: join(tmpdir(), 'pd-health-tests'),
    server: { middlewareMode: true, hmr: false, ws: false },
    optimizeDeps: { noDiscovery: true, include: [] }, oxc: { jsx: { runtime: 'automatic' } },
  })
  try {
    const { HealthReport } = await vite.ssrLoadModule('/src/pages/AdminHealthPage.jsx')
    const render = data => renderToStaticMarkup(h(HealthReport, { data }))
    assert.doesNotMatch(render({}), /Успешно|Разрешена|Доступен|Invalid Date/)
    const at = '2026-06-20T10:32:12Z'
    const html = render({
      api: 'ok', checked_at: at, backup: { status: 'ok', at, path: 'private' }, restore: null,
      push_enabled: true, push_send_enabled: false,
      push: { at, status: 'failed', accepted: 4, failed: 1, removed: 0, endpoint: 'private' },
      errors: { exception: 999999, private: 456, render: 'private' },
    })
    assert.match(html, /13:32:12 МСК/)
    assert.match(html, /Контрольное восстановление<\/dt><dd>Нет данных/)
    assert.match(html, /Принято провайдером<\/dt><dd>4/)
    assert.match(html, /Выключена/)
    assert.match(html, /Ошибка/)
    assert.match(html, /999 999\+/)
    assert.doesNotMatch(html, /private|456|доставлено/i)
  } finally {
    await vite.close()
  }
})
