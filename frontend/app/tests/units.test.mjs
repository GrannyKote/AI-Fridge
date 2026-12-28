import assert from 'node:assert/strict'
import test from 'node:test'
import { quantityForUnitChange } from '../src/lib/pantry.js'

const ml = { id: 3, base_unit: 'мл', factor: 1, name: 'мл' }
const litre = { id: 5, base_unit: 'мл', factor: 1000, name: 'л' }
const gram = { id: 2, base_unit: 'г', factor: 1, name: 'г' }
const units = [ml, litre, gram]

test('Количество сохраняется при смене масштаба', () => {
  assert.equal(quantityForUnitChange({ unitId: '3', quantity: '930' }, units, litre), '0.93')
  assert.equal(quantityForUnitChange({ unitId: '5', quantity: '0,93' }, units, ml), '930')
})

test('При правке партии нельзя перенести число из объёма в массу', () => {
  assert.equal(quantityForUnitChange({ unitId: '3', quantity: '930' }, units, gram, true), '')
})
