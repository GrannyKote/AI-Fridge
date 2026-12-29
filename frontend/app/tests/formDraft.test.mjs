import test from 'node:test'
import assert from 'node:assert/strict'
import { draftKey, readDraft, writeDraft } from '../src/lib/formDraft.js'

test('Черновики разделены по семье, режиму, пользователю и форме', () => {
  const user = {id:1, groups:[{id:2,data_mode:'real'},{id:3}]}
  const key = draftKey(user,2,'meal')
  assert.equal(draftKey(user,4,'meal'),null)
  assert.equal(draftKey({...user,id:null},2,'meal'),null)
  const map = new Map()
  globalThis.localStorage = {getItem:k=>map.get(k),setItem:(k,v)=>map.set(k,v),removeItem:k=>map.delete(k)}
  try {
    const meal = {name:'Рис',planned_at:'2027-01-01T12:00',portions:'',ingredients:[{name:'Рис',amount:''}]}
    assert.ok(writeDraft(key,meal))
    assert.deepEqual(readDraft(key),meal)
    assert.equal(readDraft(draftKey(user,3,'meal')),null)
    assert.equal(readDraft(draftKey({...user,id:3},2,'meal')),null)
    assert.equal(readDraft(draftKey({...user,groups:[{id:2,data_mode:'demo'}]},2,'meal')),null)
    const buy = draftKey(user,2,'purchase')
    const item = {name:'Рис',category:'Крупы',quantity:'2,5',unitId:'4'}
    assert.ok(writeDraft(buy,item))
    assert.equal(readDraft(draftKey(user,2,'extra')),null)
    assert.ok(writeDraft(key,null))
    assert.equal(readDraft(key),null)
    assert.deepEqual(readDraft(buy),item)
    map.set(key,'broken')
    assert.equal(readDraft(key),null)
    writeDraft(key,{...meal,ingredients:[null]})
    assert.equal(readDraft(key),null)
  } finally { delete globalThis.localStorage }
  assert.equal(writeDraft(key,{}),false)
  assert.equal(readDraft(key),null)
})
