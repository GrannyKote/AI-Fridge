import test from 'node:test'
import assert from 'node:assert/strict'
import {editableQuantity, formatAmount, parseAmount} from '../src/lib/pantry.js'

test('Количество не меняется по пути из списка через форму в покупку', () => {
  for (const value of [0.0004,0.00001,0.123456789,1/3,2,1200.75]) {
    assert.equal(parseAmount(editableQuantity(value)),value)
  }
  assert.equal(editableQuantity(null),'')
  assert.equal(formatAmount({quantity:0.0004,unit:'кг'}),'0.0004 кг')
  assert.equal(formatAmount({quantity:0.1+0.2,unit:'кг'}),'0.3 кг')
})
