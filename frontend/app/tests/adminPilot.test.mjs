import assert from 'node:assert/strict'
import test from 'node:test'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'
import { rates, review } from '../src/lib/pilotReview.js'

test('Доли только для закрытых и согласованных окон основной волны', () => {
  const row = {wave:'main',started:10,n0:10,n1:8,n2:2,pending_first:0,pending_second:0,
    unknown_second:0,withdrawn_started:0,missing_start:0}
  assert.match(rates(row), /80.*25/)
  for (const key of ['pending_first','pending_second','unknown_second','withdrawn_started','missing_start']) {
    const broken = {...row,[key]:1}
    assert.doesNotMatch(rates(broken), /%/)
    if (!key.startsWith('pending')) assert.equal(review(broken).length, 1)
  }
  assert.match(rates({...row,n1:0,n2:0}), /N2 \/ N1: Нет данных/)
  assert.doesNotMatch(rates({...row,started:0,n0:0,n1:0,n2:0}), /%/)
  assert.equal(rates({...row,wave:'preliminary'}), null)
  assert.equal(review({...row,wave:'preliminary'}).length, 2)
})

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
