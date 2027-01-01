import assert from 'node:assert/strict'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { createElement as h } from 'react'
import { renderToStaticMarkup as render } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { createServer } from 'vite'
import { loadReceipts, validGroupId } from '../src/api/pilotReceipts.js'

test('Журнал подтверждений пилота', async t => {
  const vite = await createServer({
    configFile:false, envDir:false, appType:'custom', cacheDir:join(tmpdir(),'pd-pilot-receipts'),
    server:{middlewareMode:true,hmr:false,ws:false}, optimizeDeps:{noDiscovery:true,include:[]},
    oxc:{jsx:{runtime:'automatic'}},
  })
  t.after(() => vite.close())
  const { ReceiptHistory } =
    await vite.ssrLoadModule('/src/components/PilotReceipts.jsx')
  const at = '2026-01-01T00:00:00Z'

  await t.test('Только владелец, без автоподстановки ID из адреса; подпись в аудите', async () => {
    const { default: Pilot } = await vite.ssrLoadModule('/src/pages/AdminPilotPage.jsx')
    const { AuthContext } = await vite.ssrLoadModule('/src/auth/authContext.js')
    const page = (admin_role, is_admin = true) => render(h(MemoryRouter,
      {initialEntries:['/admin/pilot?group_id=56789']},
      h(AuthContext.Provider, {value:{user:{id:42, admin_role, is_admin}}}, h(Pilot))))
    assert.match(page('owner'), /Журнал подтверждений пилота.*Открыть журнал.*Очистить/)
    assert.doesNotMatch(page('owner'), /value="56789"/)
    assert.doesNotMatch(page('owner', false), /Журнал подтверждений/)
    assert.doesNotMatch(page('analyst'), /Журнал подтверждений/)
    const { AuditEntry } = await vite.ssrLoadModule('/src/pages/AdminAuditPage.jsx')
    assert.match(render(h(AuditEntry, {item:{
      action:'admin_pilot_receipts', actor_role:'owner', actor_id:42,
      object_type:'group', object_id:23, reason:'work', result:'success', status_code:200, created_at:at,
    }})), /Просмотр журнала подтверждений пилота.*Группа № 23/)
  })

  await t.test('Пустой журнал не означает отказ; показываем только точную редакцию', () => {
    const doc = {code:'research', title:'Участие', text:'Текст <редакции>', available:true,
      version:'v1', digest:'abc', login:'never-show'}
    const history = ['shown','accepted','declined','withdrawn'].map(decision =>
      ({code:doc.code, version:'v1', digest:'abc', at, decision, login:'never-show'}))
    const view = documents => render(h(ReceiptHistory, {history, documents}))
    assert.match(render(h(ReceiptHistory, {history:[], documents:[]})), /не означает отказ/)
    const html = view([{...doc, digest:'def', text:'never-show'}, doc])
    assert.match(html, /Доступно для ознакомления.*Принято.*Не дано.*Согласие отозвано/)
    assert.match(html, /03:00:00 МСК.*Участие.*v1.*abc.*Текст &lt;редакции&gt;/)
    assert.doesNotMatch(html, /never-show|download=/)
    for (const change of [{code:'F1'}, {version:'v2'}, {digest:'xyz'}, {available:false}]) {
      const missing = view([{...doc, ...change}])
      assert.match(missing, /редакции недоступен/)
      assert.doesNotMatch(missing, /&lt;редакции&gt;/)
    }
  })

  await t.test('Только точечный GET, 404 без подробностей, отмена даже при позднем ответе', async t => {
    const results = []
    const publish = data => results.push(data)
    const first = new AbortController()
    const next = new AbortController()
    const late = Promise.withResolvers()
    const fetch = t.mock.method(globalThis, 'fetch', () => late.promise)
    for (const id of ['', '0', '-1', '01', '1e2', '1/2', '2147483648']) {
      await loadReceipts(id, first.signal, publish)
    }
    assert.equal(fetch.mock.callCount(), 0)
    assert.ok(validGroupId('2147483647'))
    const previous = loadReceipts('23', first.signal, publish)
    const [url, options] = fetch.mock.calls[0].arguments
    assert.equal(url, '/api/admin/pilot/receipts/23')
    assert.equal(options.method, 'GET')
    assert.equal(options.signal, first.signal)
    first.abort()
    fetch.mock.mockImplementation(async () => Response.json({detail:'never-show'}, {status:404}))
    await loadReceipts('24', next.signal, publish)
    late.resolve(Response.json({history:[], documents:[]}))
    await previous
    assert.deepEqual(results, [{error:'Журнал этой группы недоступен.'}])
    fetch.mock.mockImplementation(async () => Response.json({history:[], documents:[], login:'never-show'}))
    await loadReceipts('24', next.signal, publish)
    assert.deepEqual(results[1], {history:[], documents:[]})
  })
})
