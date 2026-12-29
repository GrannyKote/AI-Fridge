import test from 'node:test'
import assert from 'node:assert/strict'
import { calendarDays, selectedMeals, shiftDay } from '../src/lib/calendarDays.js'

test('Семь календарных дней без сдвига на границах года и февраля', () => {
  assert.equal(shiftDay('2026-12-29',7),'2027-01-05')
  assert.equal(shiftDay('2024-03-01',-1),'2024-02-29')
  assert.equal(shiftDay('9999-12-31',1),'')
  assert.equal(calendarDays('2026-12-29','2027-01-04',null).length,7)
  assert.deepEqual(calendarDays('2027-01-04','2026-12-29',[]),[])
})

test('Выбор дня оставляет исходный период для сводки, отмены не входят в счётчик', () => {
  const rows = [{planned_at:'2026-12-31T23:30'}, {planned_at:'2027-01-01T00:30',cooked:true},
    {planned_at:'2027-01-01T11:00',cancelled:true}]
  assert.deepEqual(calendarDays('2026-12-31','2027-01-02',rows).map(d=>d.count),[1,1,0])
  assert.deepEqual(selectedMeals(rows,'2027-01-01'),rows.slice(1))
  assert.equal(selectedMeals(rows,''),rows)
  assert.equal(rows.length,3)
})
