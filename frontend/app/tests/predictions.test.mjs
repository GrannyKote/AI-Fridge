import assert from 'node:assert/strict'
import test from 'node:test'
import { SESSION_KEY } from '../src/auth/sessionStore.js'
import { listScope } from '../src/lib/listSync.js'
import {
  confirmPrediction, estimateAmount, estimateDate, loadPredictions, predictionProduct,
} from '../src/lib/predictions.js'

const user = {id:3, login:'test', token:'test', groups:[{id:7,data_mode:'test'}]}
const item = {product_id:45,name:'Рис',category:'Крупы и макароны',quantity:300,unit:'г',reason:'Запаса на 4 дня'}
const product = {product_id:45,name:'Рис',unit:'г',remaining:400,daily_usage:100,
  usage_days:4,observed_days:14,reliability:'ok',runout_date:'2027-01-02',
  earliest_expiry:'2027-05-01',reasons:['По расходу за две недели']}
const data = {group_id:7,as_of:'2026-12-29',purchase_id:6,cold_start:false,horizon_days:7,
  next_purchase_date:'2026-12-30',purchase_reason:'По истории семьи',
  products:[product],recommendations:[item]}
const snapshot = {group_id:7,actor_id:3,purchase:{id:6,status:'planned'},items:[]}
const units = [{id:1,name:'кг'},{id:2,name:'г'}]

test('Прогноз различает нулевой запас, отсутствие оценки и даты по разные стороны нового года', () => {
  assert.equal(estimateAmount(0,'г'),'0 г')
  assert.equal(estimateAmount(1.5,'шт'),'1,5 шт')
  assert.equal(estimateAmount(null,'г'),'Нет оценки')
  assert.equal(estimateDate(null),'Нет оценки')
  assert.equal(estimateDate('2026-02-31'),'Нет оценки')
  assert.equal(estimateDate(product.runout_date),'2 янв. 2027')
})

test('Изменение оценки, надёжности, семьи или закупки требует новой сверки', () => {
  const check = (fresh = {}, sync = {}, measures = units) =>
    predictionProduct(data,item,{...data,...fresh},{...snapshot,...sync},measures,user.id)
  for (const fresh of [{as_of:'2026-12-30'}, {group_id:4}, {purchase_id:null},
    {recommendations:[]}, {cold_start:true}, {recommendations:[{...item,quantity:700}]},
    {recommendations:[{...item,unit:'кг'}]}, {products:[]}, {products:[{...product,reliability:'review'}]},
    {products:[{...product,remaining:0}]}, {products:[{...product,daily_usage:90}]}])
    assert.throws(() => check(fresh), /изменились/)
  for (const sync of [{group_id:55},{actor_id:8},{purchase:null},{purchase:{id:8,status:'planned'}},
    {items:[{name:'  рИС  ',unit:'кг'}]}]) assert.throws(() => check({},sync))
  assert.throws(() => check({},{},units.slice(0,1)),/единицу/)
  assert.deepEqual(check(),{product_id:45,name:'Рис',category:item.category,quantity:300,unit_id:2})
})

test('Чтение ничего не записывает, только явное подтверждение создаёт одну ручную позицию', async t => {
  let prediction = data
  const writes = []
  const records = new Map([[SESSION_KEY,JSON.stringify(user)]])
  const original = Object.getOwnPropertyDescriptor(globalThis,'localStorage')
  Object.defineProperty(globalThis,'localStorage',{configurable:true,value:{
    get length() { return records.size }, key:i => [...records.keys()][i], getItem:key => records.get(key),
  }})
  t.after(() => original ? Object.defineProperty(globalThis,'localStorage',original) : delete globalThis.localStorage)
  t.mock.method(globalThis,'fetch',async (url,options) => {
    if (options.method === 'POST') {
      writes.push([url,JSON.parse(options.body)])
      return Response.json({purchase_id:6})
    }
    return Response.json({
      '/api/groups/7/predictions':prediction, '/api/groups/7/purchase/sync':snapshot, '/api/units':units,
    }[url])
  })
  const controller = new AbortController()
  const confirm = () => confirmPrediction(user,data,item,controller.signal)
  assert.deepEqual(await loadPredictions(7),data)
  prediction = {...data,recommendations:[]}
  await assert.rejects(confirm,/изменились/)
  prediction = {...data,group_id:8}
  await assert.rejects(confirm,/семьи/)
  prediction = data
  const key = listScope(user,7) + ':op:12'
  records.set(key,JSON.stringify({body:{operation_id:'12'}}))
  await assert.rejects(confirm,/правки/)
  records.delete(key)
  assert.equal(writes.length,0)
  await confirm()
  assert.equal(writes[0][0],'/api/groups/7/purchase/manual')
  const body = writes[0][1]
  assert.equal(body.action,'add')
  assert.equal(body.actor_id,3)
  assert.equal(body.purchase_id,6)
  assert.equal(body.opening,false)
  assert.equal(body.product.quantity,300)
  assert.equal(body.product.unit_id,2)
  assert.match(body.operation_id,/^[0-9a-f]{32}$/)
  controller.abort()
  await assert.rejects(confirm)
  assert.equal(writes.length,1)
})
