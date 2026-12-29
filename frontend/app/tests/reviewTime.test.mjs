import {test} from 'node:test'
import assert from 'node:assert/strict'
import {editedReceiptFields,reviewClock} from '../src/lib/reviewTime.js'

test('Время сверки: пауза, длинный простой, возврат с подтверждения и новый замер', () => {
  let now = 100
  const clock = reviewClock(() => now)
  now += 5500
  assert.equal(clock.mark(false),5)
  now += 120000
  assert.equal(clock.mark(),5)
  now += 90000
  assert.equal(clock.mark(false),35)
  now += 60000
  assert.equal(clock.mark(),35)
  now += 500
  assert.equal(clock.mark(false),36)
  assert.equal(reviewClock(() => now).mark(),0)
})

test('Учитывать только итоговые отличия четырёх полей отмеченного товара от черновика', () => {
  const initialFields = {name:'Сок',price:'20',quantity:'',unit:''}
  const row = {...initialFields,initialFields,checked:true,receiptLine:true,quantity:'100',unit:'мл',price:'20,00'}
  assert.equal(editedReceiptFields([row,{...row,checked:false},{...row,receiptLine:false}]),2)
  assert.equal(editedReceiptFields([{...row,name:'Соки',price:'0'}]),4)
  assert.equal(editedReceiptFields([{...row,...initialFields,category:'Другое',unknownExpiry:true}]),0)
})
