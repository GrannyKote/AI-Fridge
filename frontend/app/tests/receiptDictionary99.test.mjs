import test from 'node:test'
import assert from 'node:assert/strict'
import {captureItems, proposeLine, pantryImport} from '../src/lib/importReview.js'

const ctx={rows:[],products:[],places:[],corrections:[],pantry:true,categories:[]}
const [item]=captureItems({mode:'receipt',items:[{name:'Филе куриное',raw:'Филе куриное 1 кг 300,00',
  suggested_name:'Куриное филе',quantity:1,unit:'кг',price:300}]})

test('Подсказка не заменяет название, не отмечает товар и не попадает в импорт',()=>{
  const line=proposeLine(item,ctx)
  assert.equal(line.name,item.name)
  assert.equal(line.raw,item.raw)
  assert.equal(line.suggestedName,item.suggested_name)
  assert.equal(line.checked,false)
  const body=pantryImport([{...line,checked:true,unknownExpiry:true,category:'Мясо и рыба'}],[{id:1,name:'кг'}],'receipt_test')
  assert.equal(body.items[0].name,item.name)
  assert.ok(!JSON.stringify(body).includes(item.suggested_name))
})

test('Ручной ввод, план, другая форма и память имеют приоритет над словарём',()=>{
  for (const change of [{manual:true},{captureMode:'product'},{barcode:'123'}])
    assert.equal(proposeLine({...item,...change},ctx).suggestedName,'')
  const row={id:1,name:item.name,unit:'кг'}
  for (const rows of [[row],[row,{...row,id:2}]])
    assert.equal(proposeLine(item,{...ctx,rows}).suggestedName,'')
  const corrections=[{key:'name:филе куриное',name:'Семейное название',category:'',placeId:''}]
  const remembered=proposeLine(item,{...ctx,corrections})
  assert.equal(remembered.name,corrections[0].name)
  assert.equal(remembered.suggestedName,'')
})
