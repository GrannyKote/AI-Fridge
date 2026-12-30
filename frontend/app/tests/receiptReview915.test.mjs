import test from 'node:test'
import assert from 'node:assert/strict'
import {correction,fragment,previousReceipt,submitImport} from '../src/lib/receiptReview.js'

test('Отменённый чек: только с разрешения и только для указанного зачисления', async ()=>{
  const body = {operation_id:'receipt_12345678',receipt:true,items:[{name:'Рис'}]}
  const conflict = {status:409,detail:{code:'receipt_undone',action_id:52}}
  const requests = []
  const send = async data=>{
    requests.push(data)
    if (!data.restore_action_id) throw conflict
    return {added:1,replayed:false}
  }
  assert.equal(await submitImport(body,send,()=>false),null)
  assert.deepEqual(requests,[body])
  assert.deepEqual(await submitImport(body,send,()=>true),{added:1,replayed:false})
  assert.deepEqual(requests,[body,body,{...body,restore_action_id:52}])
  assert.equal(body.restore_action_id,undefined)
  let prompts = 0
  await assert.rejects(submitImport(body,async()=>{throw conflict},()=>{prompts++;return true}))
  assert.equal(prompts,1)
})

test('Обычный повтор и посторонний конфликт не запускают восстановление',async()=>{
  const body = {receipt:true,items:[]}
  const replay = {added:2,replayed:true}
  assert.equal(await submitImport(body,async()=>replay,assert.fail),replay)
  for (const detail of ['Другие данные',{code:'receipt_undone',action_id:0},{code:'other',action_id:4}]) {
    const conflict = {status:409,detail}
    await assert.rejects(submitImport(body,async()=>{throw conflict},assert.fail),e=>e===conflict)
  }
})

test('Одна явная поправка, без замены других полей',()=>{
  assert.deepEqual(correction('два литра молока'),{name:'молоко',quantity:'2',unit:'л'})
  assert.deepEqual(correction('название рис'),{name:'рис'})
  assert.deepEqual(correction('цена 99,90 рублей'),{price:'99.90'})
  for (const bad of ['цена -1','цена 100.555','рис','1 кг риса и 2 л воды','']) assert.equal(correction(bad),null)
})
test('Обрезка включает все строки и не выходит за пределы фото',()=>{
  assert.deepEqual(fragment([[0,1,.2,0],[.7,.8,1,.1]]),{top:0,left:0,width:1,height:1})
  for (const bad of [undefined,[],[[0,1,0,0]],[[0,2,1,0]],[[NaN,1,1,0]]]) assert.equal(fragment(bad),null)
})
test('Повтор не зависит от порядка, учитывает цены, количество и отмену',()=>{
  const a={name:'Рис',quantity:'1',unit:'кг',price:'42,00'}
  const b={name:'Хлеб',quantity:'2',unit:'шт',price:'60'}
  const row={lines:[{...b,receipt:true},{...a,name:'рис',amount:'1.000',price:42}]}
  assert.equal(previousReceipt([a,b],[row]),row)
  for (const change of [{quantity:2},{price:41},{price:''},{unit:'г'}])
    assert.ok(!previousReceipt([{...a,...change},b],[row]))
  assert.ok(!previousReceipt([a,b,b],[row]))
  assert.ok(!previousReceipt([a,b],[{...row,undone_at:'2026-12-30'}]))
})
