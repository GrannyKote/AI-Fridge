import test from 'node:test'
import assert from 'node:assert/strict'
import { portionText, weightText } from '../src/lib/mealProgress.js'

test('Вес не подменяется нулём, неполный итог помечается', () => {
  assert.equal(weightText({portions:0,grams:null}), '')
  assert.equal(weightText({portions:2,grams:null,unknown_weight:2}), 'Вес неизвестен')
  assert.equal(weightText({portions:3,grams:50,unknown_weight:2}), '50 г по известным весам · без веса: 2 порции')
  assert.equal(weightText({portions:1,grams:50}), '50 г')
})

test('Склонение порций', () => {
  assert.deepEqual([1,3,5,11,21].map(portionText), ['1 порция','3 порции','5 порций','11 порций','21 порция'])
})
