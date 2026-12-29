import assert from 'node:assert/strict'
import test from 'node:test'
import {statusOf,badgeTextOf,deadlineText,deadlineCounter} from '../src/lib/pantry.js'

test('Без срока нет зелёной метки свежести и NaN в прогнозе', () => {
  for (const best_before of [null,undefined,'','ошибка']) {
    const item = {best_before}
    assert.equal(statusOf(item),'unknown')
    assert.equal(badgeTextOf(item),'Уточнить срок')
    assert.equal(deadlineText(item),'Срок неизвестен')
    assert.equal(deadlineCounter(item).value,'?')
  }
})
