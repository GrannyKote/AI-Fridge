import test from 'node:test'
import assert from 'node:assert/strict'
import { agenda } from '../src/lib/servings.js'
import { mealPriorities } from '../src/lib/today.js'

const today = '2026-12-31'
const row = { id:1, today, remaining:3, remaining_g:600, serving_g:200,
  best_before:'2027-01-01', daily:1, slot:'Завтрак' }
const select = (...rows) => mealPriorities(agenda(rows, today), today, 10)

test('Ближайший срок раньше риска; остаток вне плана не становится порцией', () => {
  const { first } = select(row, {...row,id:2,best_before:today,remaining:1,remaining_g:125})
  assert.deepEqual(first.map(i=>[i.row.id,i.portion.grams]), [[2,125],[1,200]])
  assert.match(first[1].warning, /не успеете съесть 200 г/)
  assert.equal(first[1].row.remaining_g,600)
})

test('Истёкшее, неизвестное и неверная дата только в проверке; пустое убрано', () => {
  const result = select({...row,best_before:'2026-12-30'}, {...row,best_before:null},
    {...row,best_before:'2027-02-29'}, {...row,remaining:null}, {...row,remaining:0})
  assert.equal(result.review.length,4)
  assert.ok(result.review.every(i => !i.days.length && i.warning))
  assert.deepEqual([result.first,result.family],[[],[]])
})

test('Из 525 г последняя порция 125 г; отметка сегодня не навязывает новую', () => {
  const plan = {...row,best_before:'2027-01-02',remaining_g:525}
  assert.deepEqual(select(plan).first[0].days.map(d=>d.grams),[200,200,125])
  const next = select({...plan,remaining:2,remaining_g:325,eaten_today:1})
  assert.equal(next.first.length,0)
  assert.equal(next.family[0].days[0].day,'2027-01-01')
})

test('Личная доля не равна общему остатку; чужая порция остаётся в плане семьи', () => {
  const batch = {...row,daily:2,remaining_g:325,remaining:2, allocations:[
    { user_id:20, slot:'Завтрак', daily:1 },{ user_id:10, slot:'Ужин', daily:1 }]}
  const {first} = select(batch)
  assert.equal(first[0].portion.grams,125)
  assert.equal(first[0].row.remaining_g,325)
  const {first:mine,family} = select({...batch,remaining:1,remaining_g:125,eaten_by_today:{10:1},eaten_today:1})
  assert.equal(mine.length,0)
  assert.equal(family[0].days[0].parts[0].user_id,20)
})
