import test from 'node:test'
import assert from 'node:assert/strict'
import { cachedList, conflictText, deliver, describeUpdate, listScope, manualEntry,
  pendingList, removeChange, saveList, storeChange } from '../src/lib/listSync.js'

function memory() {
  const entries = new Map()
  return {
    get length() { return entries.size },
    key:i => [...entries.keys()][i],
    getItem:key => entries.get(key) ?? null,
    setItem:(key, value) => entries.set(key, value),
    removeItem:key => entries.delete(key),
  }
}

const user = {id:1, groups:[{id:3, data_mode:'real'}, {id:4, data_mode:'real'}]}
const scope = listScope(user, 3)
const purchase = {id:8, status:'planned'}
const data = {actor_id:1, group_id:3, purchase, items:[], categories:[], units:[], changes:[], savedAt:100}
const add = p => manualEntry(1, p, 'add', {product:{name:'Рис', quantity:180}}, 'Рис')

test('Копия и очередь изолированы между участниками, семьями и режимами', () => {
  const local = memory()
  saveList(local, scope, data)
  storeChange(local, scope, add(purchase))
  assert.deepEqual(cachedList(local, scope, 1, 3), data)
  for (const key of [listScope(user, 4), listScope({...user, id:2}, 3),
    listScope({...user, groups:[{id:3,data_mode:'demo'}]}, 3)]) {
    assert.equal(cachedList(local, key, 1, 3), null)
    assert.deepEqual(pendingList(local, key), [])
  }
  assert.equal(cachedList(local, scope, 2, 3), null)
  local.setItem(scope, '{')
  assert.equal(cachedList(local, scope, 1, 3), null)
})

test('Ответ потерян: после перезагрузки повторяем тот же ключ, удаляем только при подтверждении', async () => {
  const local = memory()
  const entry = add(purchase)
  storeChange(local, scope, entry)
  const calls = []
  async function send(body) {
    calls.push(body)
    if (calls.length === 1) throw new Error('offline')
    return {purchase_id:8, replay:true}
  }
  await assert.rejects(deliver(local, scope, pendingList(local, scope), send), /offline/)
  assert.deepEqual(pendingList(local, scope), [entry])
  await deliver(local, scope, pendingList(local, scope), send)
  assert.deepEqual(calls, [entry.body, entry.body])
  assert.deepEqual(pendingList(local, scope), [])
})

test('Несколько первых добавлений офлайн переходят в одну созданную закупку', async () => {
  const local = memory()
  for (let i = 0; i < 3; i++) storeChange(local, scope, add(null))
  const ids = []
  await deliver(local, scope, pendingList(local, scope), async body => {
    ids.push([body.purchase_id, body.opening])
    return {purchase_id:90}
  })
  assert.deepEqual(ids, [[null,true],[90,false],[90,false]])
  assert.equal(local.length, 0)
})

test('При конфликте не перезаписываем чужую правку и не теряем хвост очереди', async () => {
  const local = memory()
  const first = add(purchase)
  const edit = manualEntry(1, purchase, 'revise', {item_id:9, quantity:300}, 'Рис')
  edit.target = {name:'Рис',unit:'г'}
  const remove = manualEntry(1, purchase, 'remove', {item_id:12}, 'Молоко')
  for (const entry of [first, edit, remove]) storeChange(local, scope, entry)
  await assert.rejects(deliver(local, scope, pendingList(local, scope), async body => {
    if (body.action === 'revise') throw new Error('409')
    return {purchase_id:8}
  }), /409/)
  assert.deepEqual(pendingList(local, scope), [edit, remove])
  const latest = {...data,items:[{id:18, name:'Рис',unit:'г',quantity:260,edits:[{author:'Ира'}]}]}
  assert.match(conflictText(edit, latest), /260 г · Ира/)
  assert.equal(edit.body.item_id, 9)
  removeChange(local, scope, edit)
  assert.deepEqual(pendingList(local, scope), [remove])
})

test('Уведомление о новой правке и смене закупки, без повторов при опросе', () => {
  const next = {...data, changes:[{id:1, author:'Ира', action:'remove'}]}
  assert.match(describeUpdate(data,next), /Ира · Удаление/)
  assert.equal(describeUpdate(next,{...next,savedAt:999}), '')
  assert.match(describeUpdate(data,{...data,purchase:{id:9}}), /закупки/)
})

test('История различает ручную позицию, меню и зачисление; не придумывает отсутствующего автора', () => {
  const describe = event => describeUpdate(data, {...data, changes:[{id:2, ...event}]})
  assert.equal(describe({action:'menu',author:'Оля',name:'Рис'}), 'Оля · Добавление из меню: Рис')
  assert.equal(describe({action:'add',author:'Ира',name:'Рис'}), 'Ира · Добавление: Рис')
  assert.match(describe({action:'complete',author:'Ира'}), /Ира · Покупки зачислены/)
  assert.equal(describe({action:'remove'}), 'Автор неизвестен · Удаление')
})
