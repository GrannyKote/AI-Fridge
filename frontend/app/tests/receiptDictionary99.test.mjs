import test from 'node:test'
import assert from 'node:assert/strict'
import {captureItems, proposeLine, pantryImport, searchBaseNames} from '../src/lib/importReview.js'

test('Ручной поиск по началу слова не угадывает по одной букве и не выдаёт больше пяти вариантов',()=>{
  const names=['Куриное филе','Молоко','Свёкла','Тофу']
  assert.deepEqual(searchBaseNames(names,'ф'),[])
  assert.deepEqual(searchBaseNames(names,'  ФИЛ '),['Куриное филе'])
  assert.deepEqual(searchBaseNames(names,'све'),['Свёкла'])
  assert.deepEqual(searchBaseNames(names,'куриное фи'),['Куриное филе'])
  assert.deepEqual(searchBaseNames(names,'иле'),[])
  assert.equal(searchBaseNames(Array(8).fill('Молоко'),'мо').length,5)
})

const ctx={rows:[],products:[],places:[],corrections:[],pantry:true,categories:[]}
test('Смысловые подсказки не отмечают покупку и уступают ручному вводу, плану и памяти',()=>{
  const input={name:'Басмати',captureMode:'receipt',raw:'Басмати 1 кг',quantity:1,unit:'кг',
    suggested_name:'Рис басмати',suggested_names:['Рис басмати','Рис']}
  const line=proposeLine(input,ctx)
  assert.deepEqual(line.nameChoices,['Рис басмати','Рис'])
  assert.equal(line.name,input.name)
  assert.equal(line.checked,false)
  for (const change of [{manual:true},{captureMode:'product'},{barcode:'123'}])
    assert.deepEqual(proposeLine({...input,...change},ctx).nameChoices,[])
  for (const change of [{rows:[{id:3,name:'Басмати',unit:'кг'}]},
    {corrections:[{key:'name:басмати',name:'Крупа',category:'',placeId:''}]}])
    assert.deepEqual(proposeLine(input,{...ctx,...change}).nameChoices,[])
  const body=pantryImport([{...line,checked:true,unknownExpiry:true,category:'Крупы'}],[{id:1,name:'кг'}],'receipt_test')
  assert.doesNotMatch(JSON.stringify(body),/nameChoices|Рис/)
})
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
