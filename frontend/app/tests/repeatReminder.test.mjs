import test from 'node:test'
import assert from 'node:assert/strict'
import { dueReminder, readReminder, reminderKey } from '../src/lib/repeatReminder.js'

test('Без согласия, после закрытия и при незавершённой закупке подсказки нет', () => {
  const p = {id:8,status:'completed',actual_date:'2026-12-01T10:00:00'}
  const day = new Date('2026-12-08T10:00:00')
  assert.equal(dueReminder({days:7},p,day),true)
  assert.equal(dueReminder({days:7},p,new Date(day-1)),false)
  for (const settings of [readReminder('missing'),{days:0},{days:7,dismissed:8},{days:14}])
    assert.equal(dueReminder(settings,p,day),false)
  assert.equal(dueReminder({days:7},{...p,status:'partial'},day),false)
  assert.notEqual(reminderKey({id:1,groups:[{id:3}]}),reminderKey({id:2,groups:[{id:3}]}))
})
