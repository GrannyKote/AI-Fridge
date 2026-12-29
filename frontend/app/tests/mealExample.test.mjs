import test from 'node:test'
import assert from 'node:assert/strict'
import { mealExample, newExample, servingGrams, totalGrams } from '../src/lib/mealExample.js'

const start = () => newExample('2028-02-28')
const step = (state, type, fields) => mealExample(state, { type, ...fields })
const checked = () => step(step(start(), 'add'), 'check')
const cooked = () => step(step(checked(), 'expiry', { date:'2028-03-01' }), 'cook')

test('Пример: сверка следует за добавлением и сама не расходует продукты', () => {
  const initial = start()
  assert.equal(step(initial, 'check'), initial)
  assert.equal(step(initial, 'cook'), initial)
  const added = step(initial, 'add')
  assert.equal(added.stage, 'check')
  assert.equal(step(added, 'cook'), added)
  const empty = { ...added, stock:added.stock.map(row => ({ ...row, available:0 })) }
  assert.equal(step(empty, 'check'), empty)
  assert.equal(checked().stage, 'cook')
  assert.deepEqual(checked().stock, initial.stock)
  assert.deepEqual(checked().days, ['2028-02-28','2028-02-29','2028-03-01'])
})

test('Пример: без срока, с неверной датой и до конца третьего дня готовка не подтверждается', () => {
  for (const date of ['', '2028-02-30', '2028-02-27', '2028-02-29', '2028-13-05']) {
    const invalid = step(step(checked(), 'expiry', {date}), 'cook')
    assert.equal(invalid.stage, 'cook')
    assert.ok(invalid.error)
    assert.deepEqual(invalid.stock, start().stock)
    assert.equal(invalid.remaining, 0)
    assert.equal(step(invalid, 'expiry', {date:'2028-03-01'}).error, '')
  }
  assert.equal(cooked().stage, 'eat')
  assert.equal(cooked().bestBefore, '2028-03-01')
})

test('Пример: 600 г готовятся один раз, ровно три дня по 200 г, повторы дня не учитываются', () => {
  const meal = cooked()
  assert.equal(totalGrams, 600)
  assert.equal(servingGrams, 200)
  assert.equal(meal.remaining, 600)
  assert.equal(step(meal, 'cook'), meal)
  assert.equal(step(meal, 'eat', {day:meal.days[1]}), meal)
  assert.deepEqual(meal.stock.map(item => item.available), [180,270])
  let state = meal
  for (const [i, day] of meal.days.entries()) {
    state = step(state, 'eat', { day })
    assert.equal(state.remaining, [400,200,0][i])
    assert.equal(step(state, 'eat', { day }), state)
    assert.equal(state.eaten, i+1)
    assert.equal(state.stock, meal.stock)
  }
  assert.equal(state.stage, 'done')
  assert.equal(step(state, 'eat'), state)
  assert.deepEqual(step(state, 'reset'), start())
})

test('Пример: все промежуточные этапы можно сбросить; каждый запуск изолирован', () => {
  const untouched = start()
  for (const state of [start(), step(start(),'add'), checked(), cooked(),
    step(cooked(),'eat',{day:'2028-02-28'})]) {
    const reset = step(state, 'reset')
    assert.deepEqual(reset, untouched)
    assert.notEqual(reset.stock, state.stock)
  }
  assert.deepEqual(start(), untouched)
  assert.deepEqual(newExample('2026-12-31').days, ['2026-12-31','2027-01-01','2027-01-02'])
})
