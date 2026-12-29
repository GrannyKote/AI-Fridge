import assert from 'node:assert/strict'
import test from 'node:test'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

test('Аналитика показывает только агрегаты, отличает повтор от N2 и пропуски от нулей', async () => {
  const vite = await createServer({
    configFile: false, appType: 'custom', cacheDir: join(tmpdir(), 'pd-analytics-tests'),
    server: { middlewareMode: true, hmr: false, ws: false },
    optimizeDeps: { noDiscovery: true, include: [] }, oxc: { jsx: { runtime: 'automatic' } },
  })
  try {
    const { AnalyticsReport } = await vite.ssrLoadModule('/src/pages/AdminAnalyticsPage.jsx')
    const render = cohorts => renderToStaticMarkup(h(AnalyticsReport, { data: {
      cohorts, as_of: '2026-12-20T12:00:00Z',
      unavailable: { ocr_errors: 'missing_verified_reference', corrections: 'missing_before_after',
        forecast_quality: 'missing_forecast_outcome' },
    } }))
    const html = render([{ wave: 'main', build: 'release', version: 'v1', started: 10,
      active_7d: 0, active_30d: 4, repeat_30d: 2, login: 'private', group_id: 123456 },
    { wave: 'dry_run', build: 'private' }])
    assert.match(html, /не утверждены/)
    assert.match(html, /не N2/)
    assert.match(html, /Активны за 7 суток<\/dt><dd>0/)
    assert.match(html, /Повтор за 30 суток<\/dt><dd>2/)
    assert.match(html, /проверенный эталон/)
    assert.match(html, /исходное предложение/)
    assert.match(html, /последующий факт/)
    assert.equal(html.match(/Нет данных\./g).length, 3)
    assert.doesNotMatch(html, /private|123456|<progress|NaN|Infinity/)
    assert.match(render([]), /Нет данных по доступным когортам/)
  } finally {
    await vite.close()
  }
})
