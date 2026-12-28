import test from 'node:test'
import assert from 'node:assert/strict'
import { replenishments } from '../src/lib/replenish.js'
const r = {name:'Рис',unit:'г',threshold:500,state:'confirmed',amount:200,best_before:'2027-01-02'}
const check = change => replenishments([{...r,...change},r],'2027-01-01')
test('Последняя сверка определяет дефицит до порога, включая нулевой остаток и отключение', () => {
  assert.equal(check({})[0].missing,300)
  assert.equal(check({amount:0,best_before:null})[0].missing,500)
  assert.equal(check({amount:500})[0].missing,0)
  assert.deepEqual(check({threshold:null}),[])
})
test('Старая сверка не заменяет неизвестный, изменившийся или просроченный остаток', () => {
  for (const v of [{state:'unknown'}, {changed:true}, {state:'stale'}, {best_before:null}, {best_before:'2026-12-31'}])
    assert.equal(check(v)[0].missing,null)
})
