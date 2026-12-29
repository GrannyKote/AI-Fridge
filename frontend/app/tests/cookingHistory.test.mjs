import test from 'node:test'
import assert from 'node:assert/strict'
import { cookingHistory } from '../src/lib/cookingHistory.js'

test('История показывает дату расхода по Москве, реальные количества, не план и не отменённую готовку', () => {
  const row = {id:4,name:'Каша',planned_at:'2026-12-28T12:00',cooked_at:'2026-12-31T22:30:00Z',
    portions:2, ingredients:[{name:'Рис',unit:'г',amount:50},{name:'Соль',unit:'г',amount:3}],amounts:[75,0]}
  const history = cookingHistory([row,{...row,undone_at:'2027-01-01T03:00:00Z'},
    {...row,cooked_at:null},{...row,cooked:false},{...row,cancelled:true}])
  assert.equal(history.length,1)
  assert.match(history[0].when,/01\.01\.(20)?27.*01:30/)
  assert.deepEqual(history[0].used,[{name:'Рис',unit:'г',amount:75}])
})
