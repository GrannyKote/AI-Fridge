import assert from 'node:assert/strict'
import test from 'node:test'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

test('Воронка отделяет отозвавших, не выводит семьи и не объявляет результат', async () => {
  const vite = await createServer({
    configFile:false, appType:'custom', cacheDir:join(tmpdir(),'pd-admin-pilot-tests'),
    server:{middlewareMode:true,hmr:false,ws:false}, optimizeDeps:{noDiscovery:true,include:[]},
    oxc:{jsx:{runtime:'automatic'}},
  })
  try {
    const { Cohort } = await vite.ssrLoadModule('/src/pages/AdminPilotPage.jsx')
    const render = data => renderToStaticMarkup(h(Cohort, {data}))
    const html = render({wave:'dry_run', build:'test-build', version:'draft',
      started:2, withdrawn_started:1, plan_created:2, stock_reviewed:1, list_approved:1,
      purchase_recorded:1, cycle_completed:0, n0:0, n1:0, n2:0, pending_first:2,
      pending_second:0, unknown_second:0, login:'never-render-this'})
    assert.match(html, /Внутренний прогон/)
    assert.match(html, /Заменять семьи нельзя/)
    assert.match(html, /Открыто первых окон<\/dt><dd>2/)
    assert.equal(html.match(/<progress /g).length, 6)
    assert.doesNotMatch(html, /never-render-this|гипотеза подтверждена|NaN|Infinity/i)
    const empty = render({wave:'main', started:0, withdrawn_started:0})
    assert.doesNotMatch(empty, /<progress|ручная сверка/)
    assert.match(empty, /Нет данных/)
  } finally {
    await vite.close()
  }
})
