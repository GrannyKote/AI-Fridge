import assert from 'node:assert/strict'
import test from 'node:test'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'
import { pilotCopy, pilotGroup, pilotPayload, submitPilot } from '../src/lib/pilot.js'

const user = {id:1, login:'test', token:'example', groups:[{id:4, data_mode:'real'}]}
const documents = ['participation','privacy','research','F1','V1','M1','M2','M3'].map(code => ({
  code, title:'Документ ' + code, text:'Только примеры <script>', version:'v1', digest:'a'.repeat(64),
  required:['participation','research'].includes(code), available:code !== 'V1',
}))
const invited = {state:'invited', wave:'dry_run', version:'v1', terms:documents[0].text, documents,
  terms_digest:'b'.repeat(64)}
const consent = {accepted:true, eligible:true, research:true, optional:[], version:'v1', terms_digest:invited.terms_digest}
const cycle = {cycle_id:12, closed:true, confirmed:false, can_confirm:true}
const record = (code, decision) => ({code, decision, version:'v1', digest:'a'.repeat(64), at:'2027-01-01T10:00:00Z'})
const history = [record('privacy','shown'), record('M1','accepted'), record('M2','declined'),
  record('M3','accepted'), record('M3','withdrawn')]
const active = {...invited, state:'active', cycles:[cycle], history}
const confirmation = {cycle_id:12, confirmed_main:true, new_plan:true, assistance:'unknown'}

test('Согласие не запускает окно и требует трёх явных отметок именно по версии приглашения', () => {
  for (const invalid of [{}, {...consent, accepted:false}, {...consent, eligible:false}, {...consent, version:'old'}])
    assert.equal(pilotPayload(invited, 'consent', invalid), null)
  assert.equal(pilotPayload({...invited, terms:' '}, 'consent', consent), null)
  for (const docs of [null, [], documents.slice(1), [...documents, documents[1]],
    documents.map(doc => doc.code === 'research' ? {...doc, text:' '} : doc)])
    assert.equal(pilotPayload({...invited, documents:docs}, 'consent', consent), null)
  for (const research of [undefined, false, 'true', 1])
    assert.equal(pilotPayload(invited, 'consent', {...consent, research}), null)
  for (const optional of [undefined, null, 'M1', ['V1'], ['privacy'], ['research'], ['M1','M1'], ['other']])
    assert.equal(pilotPayload(invited, 'consent', {...consent, optional}), null)
  const selected = {...consent, optional:['F1','M2']}
  assert.deepEqual(pilotPayload(invited, 'consent', selected), selected)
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

test('Отдельный отзыв возможен только для принятых и ещё не отозванных разрешений', () => {
  for (const code of ['privacy','participation','research','M2','M3','F1','other'])
    assert.equal(pilotPayload(active, 'revoke', {code}), null)
  for (const state of ['invited','withdrawn','unavailable'])
    assert.equal(pilotPayload({...active, state}, 'revoke', {code:'M1'}), null)
  for (const state of ['consented','active','ended'])
    assert.deepEqual(pilotPayload({...active, state}, 'revoke', {code:'M1', login:'test'}), {code:'M1'})
})

test('Копия содержит только документы и журнал, после отзыва нет текстов', () => {
  const copy = pilotCopy({...active, user, documents:documents.map(doc => ({...doc, user})),
    history:history.map(row => ({...row, user}))})
  assert.deepEqual(copy.history, history)
  assert.equal(copy.documents[0].text, documents[0].text)
  assert.doesNotMatch(JSON.stringify(copy), /user|cycles|login|token|groups/)
  const after = pilotCopy({...active, version:null, state:'withdrawn'})
  assert.deepEqual(after.documents, copy.documents)
  assert.equal(after.version, 'v1')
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
  await submitPilot(user, invited, 'consent', consent)
  await submitPilot(user, active, 'revoke', {code:'M1', user})
  assert.deepEqual(fetch.mock.calls.slice(1).map(({arguments:[url, init]}) =>
    [url, init.method, JSON.parse(init.body)]), [
    ['/api/groups/4/pilot/consent','POST',consent],
    ['/api/groups/4/pilot/revoke','POST',{code:'M1'}],
  ])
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
    assert.match(html, /старше 18 лет, нахожусь в России/)
    assert.equal(html.match(/type="checkbox"/g).length, 7)
    assert.match(html, /V1: сейчас недоступно/)
    assert.doesNotMatch(html, /Даю разрешение V1|Даю разрешение privacy/)
    assert.match(renderToStaticMarkup(h(PilotStatus, {data:invited, busy:true, error:'Ошибка'})),
      /<fieldset[^>]* disabled=""[\s\S]*role="alert">Ошибка/)
    assert.doesNotMatch(html, / checked|Войти в исследование/)
    assert.match(html, /disabled="">Дать согласие/)
    assert.match(render({state:'consented'}), /Войти в исследование/)
    const ready = render(active)
    assert.match(ready, /Мой журнал согласий/)
    assert.match(ready, /Документ privacy: Доступно для ознакомления/)
    assert.doesNotMatch(ready, /Документ privacy: Согласие дано/)
    assert.match(ready, /Отозвать только M1/)
    assert.match(ready, /Отозвать согласие/)
    assert.doesNotMatch(ready, /Отозвать только M[23]/)
    assert.doesNotMatch(ready, / checked/)
    assert.match(ready, /disabled="">Подтвердить основную закупку/)
    const partial = render({...active, cycles:[{...cycle,can_confirm:false,reason:'Частичная закупка'}]})
    assert.match(partial, /Частичная закупка/)
    assert.doesNotMatch(partial, /Подтвердить основную закупку/)
    assert.match(render({state:'ended'}), /Отозвать согласие/)
    const withdrawn = render({...active, state:'withdrawn', history:[record('participation','withdrawn')]})
    assert.match(withdrawn, /Отозвано/)
    assert.match(withdrawn, /Скачать копию/)
    assert.match(withdrawn, /Документ participation: Отозвано/)
    assert.doesNotMatch(withdrawn, /Отозвать|<input/)
  } finally {
    await vite.close()
  }
})
