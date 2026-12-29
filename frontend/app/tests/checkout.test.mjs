import test from 'node:test'
import assert from 'node:assert/strict'
import { checkoutErrors, checkoutItem, chooseTarget, needsChoice, planDifference, targetOf } from '../src/lib/checkout.js'

const row = {
  id:1, needed:180, planQuantity:260, quantity:'180', errors:{}, unit:'г', checked:true,
  placeId:'2', price:'', bestBefore:'2030-01-10',
}

test('Explicit selection changes the target without mutating the original list', () => {
  assert.equal(planDifference(row), 'В списке 180 г · по плану 260 г · разница +80 г')
  assert.ok(checkoutErrors(row).choice)
  const selected = {...row, ...chooseTarget(row,'plan')}
  assert.equal(selected.quantity,'260')
  assert.deepEqual(checkoutErrors(selected), {})
  assert.equal(checkoutItem(selected).plan_quantity,260)
  assert.equal(targetOf(selected),260)
  const original = {...selected, ...chooseTarget(selected,'list')}
  assert.equal(checkoutItem(original).plan_quantity,undefined)
  assert.equal(checkoutItem(original).quantity,180)
  assert.equal(row.quantity,'180')
})

test('Unknown shortage is not zero; skip an unneeded line without creating an empty lot', () => {
  assert.equal(needsChoice({...row, planQuantity:null}),false)
  assert.equal(needsChoice({...row, planQuantity:180}),false)
  assert.equal(chooseTarget({...row, planQuantity:0}, 'plan').checked,false)
  assert.deepEqual(checkoutErrors({...row, checked:false, quantity:''}),{})
})

test('Do not change manually entered or packaged facts when choosing target', () => {
  const actual = {...row, factEdited:true, quantity:'120,5'}
  const payload = checkoutItem({...actual, ...chooseTarget(actual, 'plan')})
  assert.equal(payload.quantity,120.5)
  assert.equal(payload.plan_quantity,260)
  const pack = {...row, quantity:'200', pack:{size:'0,1', unit:'кг', count:'2', kind:'pack'}}
  const selected = {...pack, ...chooseTarget(pack,'plan')}
  assert.equal(selected.quantity, '200')
  assert.deepEqual(checkoutErrors(selected),{})
  assert.equal(checkoutItem(selected).quantity,null)
  assert.equal(checkoutItem(selected).package.size,'0.1')
  assert.ok(checkoutErrors({...selected, quantity:'260'}).quantity)
})

test('Missing or invalid expiry requires explicit confirmation; hidden fields remain validated', () => {
  const invalid = {...row, planQuantity:null, bestBefore:'2030-02-30', price:'-1', placeId:''}
  assert.deepEqual(Object.keys(checkoutErrors(invalid)), ['bestBefore','placeId','price'])
  const explicit = {...row, planQuantity:null, unknownExpiry:true}
  assert.deepEqual(checkoutErrors(explicit), {})
  assert.equal(checkoutItem(explicit).best_before,null)
  assert.equal(checkoutItem(row).best_before,'2030-01-10')
})
