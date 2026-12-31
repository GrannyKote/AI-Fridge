import assert from 'node:assert/strict'
import test from 'node:test'
import { defaultBestBeforeOf, expiryHint, badgeTextOf, statusOf, mergeMatchingProducts } from '../src/lib/pantry.js'
import { checkoutItem } from '../src/lib/checkout.js'
import { expiryGroup, deadlineText, deadlineCounter, dateAfterDays } from '../src/lib/pantry.js'

test('Молоко 2,5% · 675 мл: прогноз берёт сохранённую дату, а не новый срок от сегодня',()=>{
  const milk={name:'Молоко 2,5%',remaining:675,unit:'мл',best_before:null,estimated_best_before:dateAfterDays(3)}
  assert.equal(expiryGroup(milk),'estimated')
  assert.equal(deadlineText(milk),'Ориентировочно до '+milk.estimated_best_before.split('-').reverse().join('.'))
  assert.deepEqual(deadlineCounter(milk),{value:3,label:'дня',status:'estimated'})
  assert.equal(deadlineCounter({...milk,estimated_best_before:dateAfterDays(0)}).label,'сегодня')
  const past={...milk,estimated_best_before:dateAfterDays(-2)}
  assert.match(deadlineText(past),/Ориентир прошёл/)
  assert.equal(deadlineCounter(past).label,'дн. назад')
  assert.equal(expiryGroup({...milk,best_before:dateAfterDays(-1)}),'expired')
  assert.equal(expiryGroup({...milk,estimated_best_before:null}),'unknown')
})

const bases=[{id:4,name:'Молоко',category:'Молочные',expires_in:3,variants:[{name:'Молоко 3,2%'}]}]
test('Базовый срок: вариант, дата покупки, високосный год, срок конкретного товара',()=>{
  assert.equal(defaultBestBeforeOf({name:'Молоко 3.2%'},bases,'2024-02-28'),'2024-03-02')
  assert.equal(defaultBestBeforeOf({base_product_id:4},bases,'2026-12-31'),'2027-01-03')
  assert.equal(defaultBestBeforeOf({base_product_id:4,expires_in:1},bases,'2026-12-31'),'2027-01-01')
  assert.equal(defaultBestBeforeOf({name:'Молоко сухое'},bases),'')
  assert.match(expiryHint({name:'Молоко'},bases,'2026-12-31'),/Ориентировочно до 03.01.2027/)
})
test('Расчётная дата не выдаётся за этикетку и не объединяет разные партии',()=>{
  const item={id:1,product_id:5,name:'Молоко',estimated_best_before:'2027-01-03',best_before:null,remaining:2}
  assert.equal(statusOf(item),'unknown')
  assert.match(badgeTextOf(item),/Ориентир: 03.01.2027/)
  assert.equal(mergeMatchingProducts([item,{...item,id:2,estimated_best_before:'2027-01-04'}]).length,2)
  const row={id:1,quantity:'1',price:'',placeId:'2',bestBefore:'2027-01-01'}
  assert.equal(checkoutItem({...row,unknownExpiry:true}).best_before,null)
  assert.equal(checkoutItem(row).best_before,'2027-01-01')
})
