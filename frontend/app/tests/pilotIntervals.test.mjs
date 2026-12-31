import assert from 'node:assert/strict'
import test from 'node:test'
import { pilotIntervals } from '../src/lib/pilotReview.js'

const row = {
  wave: 'main', started: 160, n0: 160, n1: 131, n2: 114, pending_first: 0,
  pending_second: 0, unknown_second: 0, withdrawn_started: 0, missing_start: 0,
}

test('Интервалы Уилсона совпадают с примером S05', () => {
  const { h1, h2 } = pilotIntervals(row)
  for (const [value, expected] of [[h1, ['81.88', '75.18', '87.07']], [h2, ['87.02', '80.20', '91.74']]]) {
    assert.deepEqual([value.percent, value.low, value.high].map(n => n.toFixed(2)), expected)
  }
})

test('Границы сравниваются с порогами H1 и H2 при разных N1', () => {
  for (const [key, n1, first, last] of [['h1Note', 0, 110, 130], ['h2Note', 131, 96, 113], ['h2Note', 140, 103, 121]]) {
    const note = count => pilotIntervals({ ...row, n1: n1 || count, n2: n1 ? count : 0 })[key]
    assert.match(note(first - 1), /Верхняя граница ниже/)
    assert.match(note(first), /Порог внутри/)
    assert.match(note(last), /Порог внутри/)
    assert.match(note(last + 1), /Нижняя граница не ниже/)
  }
})

test('При N1 < 100 H2 неопределённа даже при всех повторах, H1 не скрыта', () => {
  const small = pilotIntervals({ ...row, n1: 99, n2: 99 })
  assert.equal(small.h2.high, 100)
  assert.match(small.h2Note, /неопределённа/)
  assert.match(small.h1Note, /Верхняя граница ниже/)
  const zero = pilotIntervals({ ...row, n1: 0, n2: 0 })
  assert.equal(zero.h1.low, 0)
  assert.equal(zero.h2, null)
  assert.match(zero.h2Note, /неопределённа/)
  assert.match(pilotIntervals({ ...row, n1: 100, n2: 100 }).h2Note, /Нижняя граница/)
})

test('Открытые окна, сверка, пропуски и противоречия блокируют графики обеих гипотез', () => {
  for (const wave of ['dry_run', 'preliminary', 'other']) assert.equal(pilotIntervals({ ...row, wave }), null)
  const blocked = [
    { pending_first: 1 }, { pending_second: 1 }, { unknown_second: 1 }, { withdrawn_started: 1 },
    { missing_start: 1 }, { started: 161 }, { n2: 132 }, { n1: 161 }, { n1: null }, { n2: -1 },
    { n2: 0.5 }, { n2: '1' }, { missing_start: undefined }, { started: 0, n0: 0, n1: 0, n2: 0 },
  ]
  for (const change of blocked) {
    const result = pilotIntervals({ ...row, ...change })
    assert.ok(result.issue)
    assert.equal(result.h1, undefined)
    assert.equal(result.h2, undefined)
  }
})
