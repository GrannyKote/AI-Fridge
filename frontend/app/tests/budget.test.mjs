import test from 'node:test'
import assert from 'node:assert/strict'
import { budgetProgress, parseLimit } from '../src/lib/budget.js'

test('Суммы бюджета переводятся в копейки без округления ввода', () => {
  for (const [input, expected] of [['0,01', 1], ['10', 1000], ['2.1', 210], ['999999999,99', 99999999999]]) {
    assert.equal(parseLimit(input), expected)
  }
  for (const input of ['0', '0.00', '1.006', '1e4', '-3', '0,', '', '1000000000']) {
    assert.equal(parseLimit(input), null)
  }
})

test('Неполные расходы не выдают за свободные деньги', () => {
  assert.equal(budgetProgress(12300, null, true), null)
  assert.equal(budgetProgress(null, 99, false), null)
  assert.match(budgetProgress(12300, 99, true).label, /не рассчитан/)
  const high = budgetProgress(12300, 124, true)
  assert.equal(high.over, true)
  assert.equal(high.fraction, 1)
  assert.match(high.label, /не менее 1/)
  assert.match(budgetProgress(10000, 80, false).label, /Осталось 20/)
  assert.equal(budgetProgress(30, 0.1 + 0.2, false).label, 'Лимит исчерпан')
})
