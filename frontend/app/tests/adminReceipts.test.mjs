import assert from 'node:assert/strict'
import test from 'node:test'
import { join } from 'node:path'
import { tmpdir } from 'node:os'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { createServer } from 'vite'
import { blindTask, compareLabels, emptyItem, inspectLabels, joinItems, newLabels, readLabels,
  receiptSource, verifiedLabels } from '../src/lib/receiptLabels.js'

const tea = {name:'Чай ёлка', quantity:'2', unit:'шт', price:'0,10', rate:'0.05'}
const rice = {name:'Рис', quantity:'0,5', unit:'кг', price:'0.20', rate:'0,39'}
const sample = () => ({...newLabels(), id:'D01', reviewer:'R01', text:'ЧЕК\n[данные]\nИТОГО 0,30',
  items:[tea,rice], total:'0.30'})
const partner = first => ({...readLabels(JSON.stringify(blindTask(first))),reviewer:'R02',
  total:'0,3', items:[{...rice,quantity:'0.500000', rate:''},{...tea,name:'  ЧАЙ   Ёлка  '}]})

test('Задание не содержит ответов, неизменённый черновик можно продолжить локально', () => {
  const a = sample()
  const task = blindTask(a)
  assert.deepEqual(task,{type:'receipt-task',version:1,id:a.id,text:a.text})
  const next = readLabels(JSON.stringify(task))
  assert.notEqual(next.entry,a.entry)
  assert.equal(next.total,'')
  assert.equal(next.reviewer,'')
  assert.deepEqual(next.items,[emptyItem()])
  for (const doc of [a,newLabels(),{...a,items:[]}]) assert.deepEqual(readLabels(JSON.stringify(doc)),doc)
  assert.throws(() => readLabels(JSON.stringify(task),true))
})

test('Не импортируем предсказания, подделанный статус, чужую версию и неверную форму', () => {
  const a = sample()
  for (const value of [null,[a],{mode:'receipt',items:[tea]}, {...a,review:'verified'}, {...a,version:2},
    {...a,items:[{...rice,price:2}]}, {...a,items:[{...rice,raw:'OCR'}]}, {...a,items:[{...rice,unit:'пачка'}]},
    {...a,items:Array(501).fill(rice)}, {...a,text:'я'.repeat(32001)}]) {
    assert.throws(() => readLabels(JSON.stringify(value)))
  }
  assert.throws(() => readLabels('{"text":"личные данные"'),/^Error: Не удалось прочитать JSON\.$/)
})

test('Количество, сумма и округление цены не используют арифметику двоичной дроби', () => {
  const a = sample()
  const valid = inspectLabels(a)
  assert.equal(valid.sum,'0.30')
  assert.equal(valid.ready,true)
  assert.equal(inspectLabels({...a,total:'0.29'}).balanced,false)
  for (const row of [{quantity:'0'},{quantity:'1.2'},{quantity:'0001'},{quantity:'-2'}, {name:' '},
    {quantity:'1e2'}, {quantity:'1.0000001'}, {quantity:'1000000000'}, {price:'0.101'}, {rate:'0,09'},
    {price:'-1'}, {price:''}, {unit:''}]) {
    assert.equal(inspectLabels({...a,items:[{...tea,...row},rice]}).ready,false,JSON.stringify(row))
  }
  const free = {...a,total:'0',items:[{...rice,quantity:'0.000001',rate:'0',price:'0'}]}
  assert.equal(inspectLabels(free).ready,true)
  assert.equal(inspectLabels({...free,total:'',items:[emptyItem()]}).sum,null)
})

test('Лимиты splitlines, записи и обязательные поля проверяются до экспорта', () => {
  const a = sample()
  for (const change of [{text:' '},{text:'а\n'.repeat(501)}, {text:'а'.repeat(513)}, {id:' '},
    {reviewer:''},{total:'1.555'}, {items:[]}]) assert.equal(inspectLabels({...a,...change}).ready,false)
  assert.equal(inspectLabels({...a,text:'а\r\n'.repeat(500)}).ready,true)
  assert.throws(() => blindTask({...a,text:''}))
})

test('Объединяем перенос, не уничтожаем повторы или конфликтующие числа', () => {
  assert.deepEqual(joinItems([{...emptyItem(),name:'Зелёный'},tea,rice],1),
    [{...tea,name:'Зелёный Чай ёлка'},rice])
  assert.throws(() => joinItems([tea,tea],1))
  assert.throws(() => joinItems([rice],0))
})

test('Сверка двух независимых вводов по кратности, с учётом ё, без подсказок по ответу', () => {
  const a = sample(), b = partner(a)
  assert.equal(compareLabels(a,b).agrees,true)
  const changed = {...b,items:[rice,{...tea,name:'Чай елка'}]}
  assert.deepEqual(compareLabels(a,changed),{agrees:false, totalsMatch:true, mine:[0], theirs:[1]})
  const missing = {...a,items:[tea,tea,rice],total:'0.40'}
  assert.deepEqual(compareLabels(missing,b),{agrees:false,totalsMatch:false,mine:[1],theirs:[]})
  for (const other of [null,changed,{...b,id:'D02'},{...b,text:b.text+' '},{...b,reviewer:'r01'},
    {...b,entry:a.entry},{...b,total:'0'}]) assert.throws(() => verifiedLabels(a,other,true))
  assert.throws(() => verifiedLabels(a,b,false))
  assert.throws(() => verifiedLabels({...a,total:'0.31'},b,true))
  const gold = verifiedLabels(a,b,true)
  assert.deepEqual(gold,[{id:a.id,text:a.text,review:'verified',total:'0.30',items:[
    {name:tea.name,quantity:'2',unit:'шт',price:'0.10'}, {name:rice.name,quantity:'0.5',unit:'кг',price:'0.20'},
  ]}])
  assert.throws(() => readLabels(JSON.stringify(gold)))
})

test('Админка: локальный просмотр, поля и запрет выдачи эталона без сверки', async t => {
  const vite = await createServer({
    configFile:false,appType:'custom',cacheDir:join(tmpdir(),'pd-receipt-label-tests'),
    server:{middlewareMode:true,hmr:false,ws:false},optimizeDeps:{noDiscovery:true,include:[]},
    oxc:{jsx:{runtime:'automatic'}},
  })
  try {
    const {AuthContext} = await vite.ssrLoadModule('/src/auth/authContext.js')
    const {default:Page} = await vite.ssrLoadModule('/src/pages/AdminReceiptsPage.jsx')
    const fetch = t.mock.method(globalThis,'fetch',() => assert.fail('Запрос не нужен'))
    const user = {id:1,login:'owner',is_admin:true,admin_role:'owner'}
    const html = renderToStaticMarkup(h(MemoryRouter,{initialEntries:['/admin/receipts']},
      h(AuthContext.Provider,{value:{user}},h(Page))))
    for (const text of ['Разметка чеков','Обезличенный текст OCR','Добавить товар','Сравнить со вторым JSON',
      'Задание без ответов','Удалить позицию 1','Проверить разметку']) assert.ok(html.includes(text),text)
    assert.match(html,/disabled="">(?:<svg[^]*?<\/svg>)?Эталон для оценщика/)
    assert.doesNotMatch(html,/<form|action=|https?:\/\//)
    const pdf = await receiptSource(new Blob(['%PDF-1.5'],{type:'text/html'}))
    assert.equal(pdf.type,'application/pdf')
    await assert.rejects(receiptSource(new Blob(['<html>'],{type:'application/pdf'})))
    await assert.rejects(receiptSource(new Blob([])))
    assert.equal(fetch.mock.callCount(),0)
  } finally { await vite.close() }
})
