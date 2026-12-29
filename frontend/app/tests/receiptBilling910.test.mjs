import test from 'node:test'
import assert from 'node:assert/strict'
import {proposeLine,pantryImport} from '../src/lib/importReview.js'

test('Скидка уже в сумме: в кладовую не передаются повторная скидка и распознанный тариф',()=>{
  const ctx={rows:[],products:[],places:[],corrections:[],pantry:true,categories:[]}
  const row={captureMode:'receipt',name:'Рис',quantity:2,unit:'шт',price:95,discount:5,unit_price:50}
  const line=proposeLine(row,ctx)
  assert.equal(line.billing.rate,50)
  assert.equal(proposeLine({...row,captureMode:'product'},ctx).billing,null)
  const result=pantryImport([{...line,category:'Крупы',unknownExpiry:true,checked:true}],[{id:2,name:'шт'}],'test')
  assert.equal(result.items[0].price,95)
  assert.doesNotMatch(JSON.stringify(result),/billing|discount|unit_price/)
})
