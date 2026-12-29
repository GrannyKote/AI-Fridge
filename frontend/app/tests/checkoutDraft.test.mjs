import test from 'node:test'
import assert from 'node:assert/strict'
import { checkoutDraft, checkoutDraftKey, readCheckoutDraft, resumeCheckout } from '../src/lib/checkoutDraft.js'
import { writeDraft } from '../src/lib/formDraft.js'

const user = {id:8, groups:[{id:1,data_mode:'real'},{id:2,data_mode:'real'}]}
const key = checkoutDraftKey(user,1,25)
const operation = 'extra_42_43_44_45'
const row = {
  id:1, name:'Рис', unit:'г', needed:180, planQuantity:260, checked:true, quantity:'180',
  price:'', errors:{}, placeId:'1', bestBefore:'2030-02-05',
}
const extra = {...row, id:-1, planQuantity:undefined, unplanned:true,
  extra:{purchase_id:25, name:'Рис', category:'Крупы', unit_id:1}}

test('Checkout drafts are isolated by account, household, data mode and cycle and removable on success', () => {
  const values = new Map()
  globalThis.localStorage = {
    getItem:k=>values.get(k), setItem:(k,v)=>values.set(k,v), removeItem:k=>values.delete(k),
  }
  try {
    const draft = checkoutDraft([row,extra], operation, null)
    assert.ok(writeDraft(key,draft))
    assert.equal(readCheckoutDraft(key,25).rows.length,2)
    for (const other of [
      checkoutDraftKey({...user,id:9},1,25), checkoutDraftKey(user,2,25),
      checkoutDraftKey({...user,groups:[{id:1,data_mode:'demo'}]},1,25), checkoutDraftKey(user,1,26),
    ]) assert.equal(readCheckoutDraft(other,25),null)
    assert.equal(checkoutDraftKey(user,1,null),null)
    assert.equal(checkoutDraftKey(user,3,25),null)
    assert.equal(readCheckoutDraft(key,26),null)
    assert.ok(writeDraft(key,null))
    assert.equal(values.size,0)
    values.set(key,'broken')
    assert.equal(readCheckoutDraft(key,25),null)
    writeDraft(key,{...draft,rows:[{...row, price:[]}]})
    assert.equal(readCheckoutDraft(key,25),null)
  } finally { delete globalThis.localStorage }
  assert.equal(readCheckoutDraft(key,25),null)
})

test('Reopening preserves fact, expiry choice, packs, replacement and operation identifiers, not raw receipt', () => {
  const original = {...row, quantity:'200', price:'40,5', choice:'plan', unknownExpiry:true, bestBefore:'',
    pack:{kind:'pack', size:'100', count:'2', unit:'г'}, replacement:{id:3, name:'Рис круглый'},
    options:[{name:'Not persisted'}], errors:{ignored:'Not persisted'}}
  const receipt = {key:'receipt_' + 'a'.repeat(32), count:1, issues:['Not persisted']}
  const draft = checkoutDraft([original,extra], operation, receipt)
  assert.equal(JSON.stringify(draft).includes('Not persisted'),false)
  assert.equal(draft.extraKey,operation)
  const restored = resumeCheckout(draft,[row])
  assert.equal(restored.changed,false)
  assert.equal(restored.receipt.key,receipt.key)
  const [fact,addition] = restored.rows
  for (const property of ['quantity','price','choice','unknownExpiry','bestBefore','pack','replacement'])
    assert.deepEqual(fact[property],original[property])
  assert.deepEqual(addition.extra,extra.extra)
})

test('A changed list cannot silently restore deleted lines or stale plan targets', () => {
  const draft = checkoutDraft([
    {...row, choice:'plan', quantity:'260'},
    {...row, id:2, factEdited:true, quantity:'120,5', choice:'plan'},
    {...row, id:3},
  ],operation,null)
  const result = resumeCheckout(draft,[
    {...row, planQuantity:300}, {...row, id:2, planQuantity:null}, {...row, id:4},
  ])
  assert.equal(result.changed,true)
  assert.deepEqual(result.rows.map(r => r.id),[1,2,4])
  assert.equal(result.rows[0].quantity,'180')
  assert.equal(result.rows[0].choice,null)
  assert.equal(result.rows[1].quantity,'120,5')
  assert.equal(result.rows[1].choice,null)
  assert.equal(result.rows[2].checked,false)
})
