import assert from 'node:assert/strict'
import test from 'node:test'
import { familyApi } from '../src/api/family.js'
import { invitationCode, preferenceLabels, readInvitation, rememberFamily, restoreFamily, withActiveFamily } from '../src/lib/family.js'

const code = 'a_0-1bCDEFghijklMNop43'
const groups = [{id:2, data_mode:'real'}, {id:5, data_mode:'real'}]
const account = {id:4, groups, login:'ivan', token:'session'}

test('Ссылка хранит приглашение только во фрагменте и скрывает его до перехода ко входу', () => {
  const location = new URL('https://app.test/settings#invite=' + code)
  const state = { idx:3 }
  const history = { state, replaceState(...args) { assert.deepEqual(args, [state,'','/settings#family']) } }
  assert.equal(readInvitation({location, history}), code)
  assert.equal(invitationCode(' ' + code + ' '), code)
  assert.equal(invitationCode(location.href), code)
  for (const bad of [code.slice(1), code+'!', 'https://app.test/settings?invite='+code,
    'https://app.test/other#invite='+code, 'file:///settings#invite='+code]) {
    assert.equal(invitationCode(bad), '')
  }
})

test('Смена семьи не изменяет исходные данные и не добавляет непроверенные группы', () => {
  const next = withActiveFamily(account, groups, 5)
  assert.deepEqual(next.groups.map(g => g.id), [5,2])
  assert.equal(next.token, account.token)
  assert.deepEqual(account.groups.map(g => g.id), [2,5])
  assert.throws(() => withActiveFamily(account, groups, 1), /недоступна/)
  assert.deepEqual(withActiveFamily(next, next.groups, 2), account)
})

test('Последняя семья привязана к аккаунту, режиму и актуальным правам', t => {
  const memory = new Map()
  globalThis.localStorage = { getItem:k => memory.get(k), setItem:(k,v) => memory.set(k,v) }
  t.after(() => { delete globalThis.localStorage })
  rememberFamily(withActiveFamily(account, groups, 5))
  assert.equal(restoreFamily(account).groups[0].id, 5)
  assert.equal(restoreFamily({...account, id:6}).groups[0].id, 2)
  assert.equal(restoreFamily({...account, groups:[groups[0]]}).groups[0].id, 2)
  assert.equal(restoreFamily({...account, groups:groups.map(g => ({...g, data_mode:'demo'}))}).groups[0].id, 2)
})

test('Предпросмотр и вступление разделены, код не попадает в путь запроса', async t => {
  const calls = []
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    calls.push([url, options.method, JSON.parse(options.body)])
    return Response.json({})
  })
  await familyApi.preview(code)
  assert.deepEqual(calls, [['/api/families/preview', 'POST', {code}]])
  await familyApi.join(code, 5)
  assert.deepEqual(calls[1], ['/api/families/join', 'POST', {code, group_id:5}])
  await familyApi.assign(5, 7, null)
  assert.deepEqual(calls[2], ['/api/groups/5/family/assignee', 'PUT', {purchase_id:7, assignee_id:null}])
})

test('Настройки меню: пустой список очищает выбор, длина и количество проверяются до отправки', () => {
  assert.deepEqual(preferenceLabels(' , ; '), [])
  assert.deepEqual(preferenceLabels(' Рис, суп; томатная паста '), ['Рис','суп','томатная паста'])
  assert.throws(() => preferenceLabels('а'.repeat(81)), /80/)
  assert.throws(() => preferenceLabels('лук,'.repeat(41)), /40/)
})
