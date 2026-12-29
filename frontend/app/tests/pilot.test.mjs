import assert from 'node:assert/strict'
import test from 'node:test'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'
import { pilotGroup, pilotPayload, submitPilot } from '../src/lib/pilot.js'

const user = {id:1, login:'test', token:'example', groups:[{id:4, data_mode:'real'}]}
const invited = {state:'invited', wave:'dry_run', version:'v1', terms:'Только примеры <script>',
  terms_digest:'b'.repeat(64)}
const consent = {accepted:true, eligible:true, version:'v1', terms_digest:invited.terms_digest}
const cycle = {cycle_id:12, closed:true, confirmed:false, can_confirm:true}
const active = {...invited, state:'active', cycles:[cycle]}
const confirmation = {cycle_id:12, confirmed_main:true, new_plan:true, assistance:'unknown'}

test('Согласие не запускает окно и требует двух решений именно по версии приглашения', () => {
  for (const invalid of [{}, {...consent, accepted:false}, {...consent, eligible:false}, {...consent, version:'old'}])
    assert.equal(pilotPayload(invited, 'consent', invalid), null)
  assert.equal(pilotPayload({...invited, terms:' '}, 'consent', consent), null)
  for (const terms_digest of [null, 'b', 'a'.repeat(64)])
    assert.equal(pilotPayload({...invited, terms_digest}, 'consent', consent), null)
  assert.deepEqual(pilotPayload(invited, 'consent', {...consent, login:'example'}), consent)
  assert.equal(pilotPayload(invited, 'start'), null)
  assert.deepEqual(pilotPayload({state:'consented'}, 'start'), {})
  for (const state of ['consented','active','ended']) {
    assert.equal(pilotPayload({state}, 'withdraw'), null)
    assert.deepEqual(pilotPayload({state}, 'withdraw', {withdraw:true}), {})
  }
})

test('Закрытого списка недостаточно. Нужны допуск, основной факт, новый план и ответ о помощи', () => {
  for (const invalid of [{can_confirm:false}, {confirmed:true}, {cycle_id:13}])
    assert.equal(pilotPayload({...active, cycles:[{...cycle, ...invalid}]}, 'confirm', confirmation), null)
  for (const invalid of [{confirmed_main:false}, {new_plan:false}, {assistance:''}, {assistance:'free text'}])
    assert.equal(pilotPayload(active, 'confirm', {...confirmation, ...invalid}), null)
  for (const state of ['ended','withdrawn','unavailable','invited','consented'])
    assert.equal(pilotPayload({...active, state}, 'confirm', confirmation), null)
  for (const assistance of ['unknown','technical','guided','none']) {
    const answer = {...confirmation, assistance}
    assert.deepEqual(pilotPayload(active, 'confirm', answer), answer)
  }
})

test('Нет трекинга и повторов. После смены профиля POST не уходит; лишние поля отброшены', async t => {
  const oldStorage = globalThis.localStorage
  t.after(() => {
    if (oldStorage) globalThis.localStorage = oldStorage
    else delete globalThis.localStorage
  })
  let current = user
  globalThis.localStorage = {getItem:() => JSON.stringify(current)}
  const fetch = t.mock.method(globalThis, 'fetch', async () => Response.json({...active, cycles:[]}))
  for (const mode of ['demo', 'legacy', undefined])
    assert.equal(pilotGroup({...user, groups:[{id:4,data_mode:mode}]}), null)
  assert.equal(pilotGroup({...user,is_admin:true}), null)
  assert.throws(() => submitPilot(user, {state:'unavailable'}, 'consent', consent))
  for (const other of [null, {...user, token:'changed'}, {...user,groups:[{id:3,data_mode:'real'}]}]) {
    current = other
    assert.throws(() => submitPilot(user, active, 'confirm', confirmation))
  }
  assert.equal(fetch.mock.callCount(), 0)
  current = user
  await submitPilot(user, active, 'confirm', {...confirmation, login:'secret', items:['rice']})
  assert.equal(fetch.mock.callCount(), 1)
  const [path, options] = fetch.mock.calls[0].arguments
  assert.equal(path, '/api/groups/4/pilot/confirm')
  assert.equal(options.method, 'POST')
  assert.deepEqual(JSON.parse(options.body), confirmation)
})

test('Настройки скрывают обычную семью, не предвыбирают решения и сохраняют возможность отзыва', async () => {
  const vite = await createServer({
    configFile:false, appType:'custom', cacheDir:join(tmpdir(),'pd-pilot-tests'),
    server:{middlewareMode:true,hmr:false,ws:false}, optimizeDeps:{noDiscovery:true,include:[]},
    oxc:{jsx:{runtime:'automatic'}},
  })
  try {
    const { PilotStatus } = await vite.ssrLoadModule('/src/components/PilotPanel.jsx')
    const render = data => renderToStaticMarkup(h(PilotStatus, {data, busy:false}))
    assert.equal(render({state:'unavailable'}), '')
    const html = render(invited)
    assert.match(html, /вымышленные данные/)
    assert.match(html, /&lt;script&gt;/)
    assert.doesNotMatch(html, / checked|Войти в исследование/)
    assert.match(html, /disabled="">Дать согласие/)
    assert.match(render({state:'consented'}), /Войти в исследование/)
    const ready = render(active)
    assert.doesNotMatch(ready, / checked/)
    assert.match(ready, /disabled="">Подтвердить основную закупку/)
    const partial = render({...active, cycles:[{...cycle,can_confirm:false,reason:'Частичная закупка'}]})
    assert.match(partial, /Частичная закупка/)
    assert.doesNotMatch(partial, /Подтвердить основную закупку/)
    assert.match(render({state:'ended'}), /Отозвать согласие/)
    assert.doesNotMatch(render({...active, state:'withdrawn'}), /<button|<input/)
  } finally {
    await vite.close()
  }
})
