import test from 'node:test'
import assert from 'node:assert/strict'
import { planSupply } from '../src/lib/planSupply.js'

const group = {key:'рис',unit:'г',total:360,parts:[{amount:360,date:'2027-01-02'}]}
const today = '2027-01-01'
const projected = [{name:'рис',unit:'г',plan_quantity:260}]

test('Расчёт партий до сверки, ручное подтверждение и повторный цикл', () => {
  const expected = {automatic:true,used:100,missing:260}
  assert.deepEqual(planSupply(group,null,today,projected),expected)
  const review = {state:'confirmed',amount:120,best_before:'2027-01-04'}
  assert.deepEqual(planSupply(group,review,today,projected),{used:120,missing:240})
  assert.deepEqual(planSupply(group,{...review,changed:true},today,projected),expected)
  assert.equal(planSupply(group,null,today,[{...projected[0],plan_quantity:0}]).missing,0)
})

test('Отказ от подсказки при неизвестном остатке, конфликте мер и неполном составе', () => {
  for (const state of ['unknown','stale']) assert.ok(planSupply(group,{state},today,projected).reason)
  for (const patch of [{plan_quantity:null},{plan_quantity:500},{unit:'шт'},{name:'соль'}])
    assert.ok(planSupply(group,null,today,[{...projected[0],...patch}]).reason)
  assert.ok(planSupply({...group,total:null},null,today,projected).reason)
  assert.ok(planSupply({...group,incompatible:true},null,today,projected).reason)
  assert.ok(planSupply(group,null,today,null).reason)
})
