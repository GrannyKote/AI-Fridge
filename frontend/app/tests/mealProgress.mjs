import test from 'node:test'
import assert from 'node:assert/strict'
import { discardedCostText, portionText, weightText } from '../src/lib/mealProgress.js'

test('Оценка отходов: известный ноль, неизвестная и неполная суммы различаются', () => {
  assert.equal(discardedCostText({amount:null,priced:0,missing:1}), 'Нет данных')
  assert.equal(discardedCostText(undefined), 'Нет данных')
  assert.match(discardedCostText({amount:0,priced:1,missing:0}), /^0\s₽$/)
  assert.match(discardedCostText({amount:30,priced:1,missing:1}), /^30\s₽ · неполная сумма, без оценки: 1 из 2 отметок$/)
})

test('Вес не подменяется нулём, неполный итог помечается', () => {
  assert.equal(weightText({portions:0,grams:null}), '')
  assert.equal(weightText({portions:2,grams:null,unknown_weight:2}), 'Вес неизвестен')
  assert.equal(weightText({portions:3,grams:50,unknown_weight:2}), '50 г по известным весам · без веса: 2 порции')
  assert.equal(weightText({portions:1,grams:50}), '50 г')
})

test('Склонение порций', () => {
  assert.deepEqual([1,3,5,11,21].map(portionText), ['1 порция','3 порции','5 порций','11 порций','21 порция'])
})
