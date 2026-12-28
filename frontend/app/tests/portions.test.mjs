import test from 'node:test'
import assert from 'node:assert/strict'
import { presetsFor, defaultPresetPortion } from '../src/lib/portions.js'

test('Маленькая порция массы не исчезает, штуки начинаются с одной', () => {
  assert.equal(presetsFor(1, 'г')[0].portion, 0.25)
  assert.equal(defaultPresetPortion(1, 'шт'), '1')
  assert.equal(presetsFor(0.125, 'л').at(-1).portion, 0.125)
})
