import test from 'node:test'
import assert from 'node:assert/strict'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'
import { pantryImport, proposeLine } from '../src/lib/importReview.js'
import { receiptIssues } from '../src/lib/receiptQuality.js'

const context = {rows:[], products:[], places:[], categories:[], corrections:[], pantry:true}
const rice = proposeLine({captureMode:'receipt', name:'Рис', quantity:1, unit:'кг', price:98.5}, context)
const hints = patch => receiptIssues([{...rice, ...patch}])[0].join(' ')

test('Проверка чека не зависит от выбора строки и не примешивает другие режимы', () => {
  assert.deepEqual(receiptIssues([]), [])
  const manual = proposeLine({manual:true, name:'Рис'}, context)
  const voice = proposeLine({captureMode:'voice', name:'Рис'}, context)
  const gap = {...rice, price:'', quantity:'', name:'???'}
  const result = receiptIssues([manual, gap, voice, rice])
  assert.deepEqual(result.map(row => row.length), [0,3,0,0])
  assert.match(result[1].join(' '), /цены.*количество.*название/)
  assert.deepEqual(receiptIssues([{...gap, checked:true}]), [result[1]])
})

test('Ноль не пропуск цены, скидка не применяется снова, дробный вес допустим', () => {
  for (const price of ['0', 0, '0,00', '98.50']) {
    assert.equal(hints({price, quantity:'0,525', billing:{rate:200, discount:6.5}}), '')
  }
  for (const price of [null, ' ', '1.234', '17,', '-1']) assert.match(hints({price}), /цен/)
  for (const patch of [{unit:''}, {quantity:0}, {quantity:'1,'}, {quantity:'0,5',unit:'шт'}]) {
    assert.match(hints(patch), /количество и единицу/)
  }
})

test('Подозрительное имя и вариант словаря требуют сверки, исправленное имя снимает подсказку', () => {
  for (const name of ['', '1', 'М?локо', 'М0локо', 'С\uFFFDр']) assert.match(hints({name}), /название/)
  const proposal = {name:'Басмати', nameChoices:['Рис басмати'], suggestedName:'Рис басмати'}
  assert.match(hints(proposal), /название/)
  assert.equal(hints({...proposal, name:'Рис басмати', nameChoices:[], suggestedName:''}), '')
  assert.equal(hints({name:'Молоко 2,5%'}), '')
})

test('Совпадение по всем полям подсвечивается с двух сторон, но строки остаются на местах', () => {
  const other = Object.freeze({...rice, name:'  рИС  ', quantity:'01,00', price:'98,50', checked:true})
  const lines = Object.freeze([Object.freeze(rice), {...rice, price:'98,51'}, other, other])
  const result = receiptIssues(lines)
  assert.deepEqual(result.map(row => row.length), [1,0,1,1])
  assert.match(result[0][0], /Возможный повтор строки 3/)
  assert.match(result[2][0], /повтор строки 1/)
  assert.equal(lines[0].checked, false)
  assert.equal(lines[2].checked, true)
  for (const change of [{quantity:'2'}, {price:'99'}, {unit:'г'}, {name:'Рис белый'}, {distinct:true}]) {
    assert.deepEqual(receiptIssues([rice, {...rice,...change}]), [[],[]])
  }
  for (const missing of [{price:''}, {name:''}, {unit:''}, {quantity:''}]) {
    const row = {...rice, ...missing}
    assert.doesNotMatch(receiptIssues([row,row]).flat().join(' '), /повтор/)
  }
})

test('Подтверждённые одинаковые партии остаются отдельными, необязательная цена не блокирует импорт', () => {
  const item = {...rice, distinct:true, checked:true, category:'Крупы', unknownExpiry:true}
  const lines = [item, {...item}, {...item, name:'Пшено', price:''}]
  const result = receiptIssues(lines)
  assert.deepEqual(result.map(row => row.length), [0,0,1])
  const body = pantryImport(lines, [{id:1,name:'кг'}], 'receipt_test')
  assert.deepEqual(body.items.map(row => row.price), [98.5,98.5,null])
  assert.doesNotMatch(JSON.stringify(body), /Нет цены|повтор/)
})

test('Сводка сохраняет исходную нумерацию и не добавляет по кнопке на каждую из 500 строк', async () => {
  const vite = await createServer({
    configFile:false, envDir:false, appType:'custom', cacheDir:join(tmpdir(),'pd-receipt-quality-tests'),
    server:{middlewareMode:true,hmr:false}, optimizeDeps:{noDiscovery:true,include:[]},
    oxc:{jsx:{runtime:'automatic'}},
  })
  try {
    const {ReceiptQualityHint, ReceiptQualitySummary} = await vite.ssrLoadModule('/src/components/ReceiptQuality.jsx')
    const summary = issues => renderToStaticMarkup(h(ReceiptQualitySummary, {issues}))
    const hint = issues => renderToStaticMarkup(h(ReceiptQualityHint, {issues}))
    assert.equal(summary([[],[]]), '')
    assert.equal(hint([]), '')
    const issues = receiptIssues([rice, {...rice, price:''}])
    const html = summary(issues)
    assert.match(html, /role="status">Строки для сверки: 1/)
    assert.match(html, /type="button" aria-controls="receipt-line-1"/)
    assert.match(html, /К строке 2/)
    assert.doesNotMatch(html, /disabled|role="alert"|receipt-line-0/)
    assert.match(hint(issues[1]), /Нет цены/)
    const long = summary(Array(500).fill(issues[1]))
    assert.match(long, /Строка 500/)
    assert.equal(long.match(/<button/g).length, 1)
  } finally { await vite.close() }
})
