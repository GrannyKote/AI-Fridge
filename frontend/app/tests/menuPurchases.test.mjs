import test from 'node:test'
import assert from 'node:assert/strict'
import {mealNeeds} from '../src/lib/mealNeeds.js'
import {menuPurchases,addMenuPurchases} from '../src/lib/menuPurchases.js'

const day='2026-12-31'
const {needs}=mealNeeds([{id:7,version:2,name:'Овсянка с бананом',planned_at:day+'T09:00',
  ingredients:[{name:'Овсяные хлопья',unit:'г'},{name:'Молоко',unit:'мл'},{name:'Банан',unit:'шт'}],
  amounts:[100,400,1]}])
const units=['г','мл','шт'].map((name,i)=>({name,id:i+1}))

test('Неизвестный остаток: предложить количество по рецепту без записи о наличии',async()=>{
  const items=menuPurchases(needs,[],day,[],[])
  assert.deepEqual(items.map(i=>[i.quantity,i.unchecked]),[['100',true],['400',true],['1',true]])
  const sent=[]
  await addMenuPurchases(items,units,undefined,body=>sent.push(body),async()=>12)
  assert.deepEqual(sent.map(i=>i.purchase_id),[undefined,12,12])
  assert.deepEqual(sent[0].meal_source.versions,{7:2})
  assert.deepEqual(sent.map(i=>i.quantity),[100,400,1])
})
test('Вычесть подтверждённое, не дублировать список и не добавлять то, что уже есть',async()=>{
  const items=menuPurchases(needs,[{name:'Молоко',unit:'мл',state:'confirmed',amount:150,best_before:day}],
    day,[{name:'банан',unit:'шт',plan_quantity:0}],[{name:'овсяные хлопья'}])
  const sent=[]
  await addMenuPurchases(items,units,12,body=>sent.push(body))
  assert.deepEqual(sent.map(i=>[i.name,i.quantity]),[['Молоко',250]])
})
test('Неполный состав и несовместимые единицы не превращаются в заказ',()=>{
  assert.deepEqual(menuPurchases([{...needs[0],total:null},{...needs[1],incompatible:true}],[],day,[],[]),[])
})
test('При ошибке не продолжать, при повторе учитывать уже добавленное',async()=>{
  const saved=[]
  await assert.rejects(addMenuPurchases(menuPurchases(needs,[],day,[],[]),units,12,body=>{
    if(saved.length) throw new Error('Список изменился')
    saved.push(body)
  }),/Список изменился/)
  assert.equal(saved.length,1)
  await addMenuPurchases(menuPurchases(needs,[],day,[],saved),units,12,body=>saved.push(body))
  assert.deepEqual(saved.map(i=>i.name),['Овсяные хлопья','Молоко','Банан'])
})
