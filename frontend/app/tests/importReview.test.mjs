import test from 'node:test'
import assert from 'node:assert/strict'
import { checkoutDraft } from '../src/lib/checkoutDraft.js'
import { checkoutItem } from '../src/lib/checkout.js'
import {
  captureForm, captureItems, fiscalCheck, forgetCorrection, importProblem, memoryKey, mergeImport, pantryImport,
  proposeLine, readCorrections, rememberCorrections, suggestPlace, validatePhoto,
} from '../src/lib/importReview.js'

const rows = [
  {name:'Рис', id:7, unit:'г', category:'Крупы', price:'', quantity:'150', checked:true, placeId:'1'},
  {name:'Кефир',id:9, unit:'л', category:'Молочные', quantity:'2', checked:true},
]
const places = [{id:1,name:'Шкаф'},{id:2,name:'Холодильник'}]
const units = [{name:'г',id:1},{name:'л',id:2},{name:'кг',id:3}]
const settings = {units,purchaseId:5,onlyImported:true}
const context = {rows, places, products:[], corrections:[]}
const rice = proposeLine({name:'рис',quantity:0.3,unit:'кг',price:42},context)
const drink = proposeLine({name:'кефир',quantity:900,unit:'мл'},context)

test('Подсказки закупки ждут зачисления, исключают замены и не попадают в черновик или запрос', () => {
  const mem = new Map()
  globalThis.localStorage = {getItem:k=>mem.get(k),setItem:(k,v)=>mem.set(k,v)}
  try {
    const [row] = mergeImport(rows,[{...rice,remember:true,memoryId:'name:только локально'}],settings)
    assert.equal(mem.size,0)
    assert.doesNotMatch(JSON.stringify([checkoutItem(row),checkoutDraft([row],'extra_123')]),/только локально|memoryId|remember/)
    assert.ok(rememberCorrections('test',[{...row,checked:false},{...row,replacement:{id:1}}]))
    assert.equal(mem.size,0)
    assert.ok(rememberCorrections('test',[{...row,placeId:'2'}]))
    assert.deepEqual(readCorrections('test'),[{key:row.memoryId,name:'Рис',category:'Крупы',placeId:'2'}])
    const conflict = {...row,name:'Чай'}
    for (const entries of [[row,conflict,row],[conflict,row],[row,{...row,placeId:'3'}]]) {
      assert.equal(rememberCorrections('test',[...entries,{...drink,remember:true,placeId:'1'}]),false)
      assert.equal(readCorrections('test')[0].placeId,'2')
      assert.equal(readCorrections('test')[1].name,'Кефир')
    }
  } finally { delete globalThis.localStorage }
})

test('QR и срок не создают продукты, штрихкод не угадывает товар, фото проверяется до отправки', () => {
  for (const mode of ['qr','expiry']) assert.deepEqual(captureItems({mode,items:[rice]}),[])
  const [item] = captureItems({mode:'barcode',code:'4601234567893'})
  assert.equal(item.name,'')
  assert.equal(item.quantity,undefined)
  assert.throws(() => validatePhoto({type:'image/gif',size:500}))
  assert.throws(() => validatePhoto({type:'image/jpeg',size:8*1024*1024+1}))
  assert.doesNotThrow(() => validatePhoto({type:'image/webp',size:8*1024*1024}))
})

test('Внешний вид: только файл, нет автоматически отмеченного количества или единицы', () => {
  assert.throws(() => captureForm('appearance',null,'Банан'), /фото/)
  const photo = new File(['test'],'sample.jpg',{type:'image/jpeg'})
  const form = captureForm('appearance',photo,'Секретный текст')
  assert.deepEqual([...form.keys()],['file'])
  assert.equal(form.get('file').size,photo.size)
  const text = captureForm('receipt',null,' Рис 500 г ')
  assert.deepEqual([...text.entries()],[['text','Рис 500 г']])
  const [item] = captureItems({mode:'appearance',items:[{name:'Банан',quantity:null,unit:null}]})
  const line = proposeLine(item,{...context,pantry:true})
  assert.equal(line.checked,false)
  assert.equal(line.quantity,'')
  assert.equal(line.unit,'')
})

test('Сумма QR сравнивается в копейках только с отмеченными строками и известными ценами', () => {
  const receipt = {total:0.3}
  assert.equal(fiscalCheck(receipt,[]),'')
  assert.match(fiscalCheck(receipt,[{price:'0,1'},{price:'0.2'}]), /совпадает/)
  assert.match(fiscalCheck(receipt,[{price:'1,00'}]), /отличается/)
  assert.match(fiscalCheck(receipt,[{price:''}]), /не хватает цен/)
})

test('Сверка предварительная, пропущенные строки снимаются по выбору, единицы конвертируются', () => {
  const [a,b] = mergeImport(rows,[rice,drink],settings)
  assert.equal(a.quantity,'300')
  assert.equal(a.price,'42')
  assert.equal(b.quantity,'0.9')
  assert.equal(rows[0].quantity,'150')
  assert.equal(mergeImport(rows,[rice],settings)[1].checked,false)
  assert.equal(mergeImport(rows,[rice],{...settings,onlyImported:false})[1].checked,true)
  assert.throws(() => mergeImport(rows,[{...rice,unit:'мл'}],settings),/Разные единицы/)
  assert.throws(() => mergeImport(rows,[rice,{...rice}],settings),/Две строки/)
  assert.equal(proposeLine(rice,{...context,rows:[...rows,rows[0]]}).checked,false)
})

test('Внеплановые товары добавляются по явному выбору, без создания строк списка', () => {
  const line = {...rice,name:'Мука',target:'extra',bestBefore:'2030-01-01'}
  const result = mergeImport(rows,[line],settings)
  const item = result.at(-1)
  assert.equal(item.unplanned,true)
  assert.deepEqual(item.extra,{name:'Мука',unit_id:3,purchase_id:5,category:'Крупы'})
  assert.equal(item.id,-1)
  assert.equal(item.bestBefore,'2030-01-01')
  assert.throws(() => mergeImport(rows,[{...line,category:''}],settings),/категорию/)
})

test('Массовый импорт без закупки требует сверить срок и дубли; не отправляет текст чека', () => {
  const item = {...rice,unknownExpiry:true,raw:'личное'}
  const key = 'receipt_' + 'a'.repeat(32)
  const result = pantryImport([item,{...drink,checked:false}],units,key)
  assert.deepEqual(result,{operation_id:key,items:[{
    name:'Рис',quantity:0.3,unit_id:3,category:'Крупы',price:42,storage_place_id:1,best_before:null,
  }]})
  assert.throws(() => pantryImport([rice],units,key),/срок/)
  assert.throws(() => pantryImport([item,{...item}],units,key),/Повтор/)
  assert.throws(() => pantryImport(Array(101).fill(item),units,key),/100/)
  assert.ok(importProblem({...item,unit:'шт',quantity:'0,1'},[],[],true))
})

test('Подсказка по истории не смешивает разные места, пользовательская поправка изолирована', () => {
  const prior = {name:'Рис',category:'Крупы',storage_place_id:1}
  assert.equal(suggestPlace('рис','Крупы',places,[prior]).placeId,'1')
  assert.equal(suggestPlace('рис','Крупы',places,[prior,{...prior,storage_place_id:2}]).placeId,'')
  assert.equal(suggestPlace('Кефир','Молочные',places,[]).placeId,'2')
  const user = {id:1,groups:[{id:2,data_mode:'real'},{id:3,data_mode:'real'}]}
  const key = memoryKey(user,2)
  const mem = new Map()
  globalThis.localStorage = {getItem:k=>mem.get(k),setItem:(k,v)=>mem.set(k,v)}
  try {
    const line = {...rice,memoryId:'barcode:4601234567893',remember:true,raw:'личное'}
    assert.ok(rememberCorrections(key,[line,{...rice,remember:false}]))
    assert.deepEqual(readCorrections(key),[{name:'Рис',category:'Крупы',key:line.memoryId,placeId:'1'}])
    for (const scope of [memoryKey(user,3),memoryKey({...user,id:4},2),
      memoryKey({...user,groups:[{id:2,data_mode:'demo'}]},2)]) assert.deepEqual(readCorrections(scope),[])
    const again = proposeLine({barcode:'4601234567893'}, {...context,corrections:readCorrections(key)})
    assert.equal(again.name,'Рис')
    assert.equal(again.quantity,'')
    assert.equal(again.price,'')
    assert.ok(forgetCorrection(key,line.memoryId))
    assert.deepEqual(readCorrections(key),[])
  } finally { delete globalThis.localStorage }
})
