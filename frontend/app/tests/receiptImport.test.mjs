import assert from 'node:assert/strict'
import test from 'node:test'
import { readFileSync } from 'node:fs'
import { importReceipt } from '../src/lib/receiptImport.js'

const rows = [{id:1,name:'Рис',unit:'г',quantity:'500',checked:true}, {id:2,name:'Соль',unit:'г',checked:true}]
const rice = {name:' рис ',quantity:0.3,unit:'кг',price:42}
const receipt = {operation_id:'receipt_'+'a'.repeat(32),source:'file',items:[rice]}

test('Пример сверки с внеплановой строкой', () => {
  const file = JSON.parse(readFileSync(new URL('./fixtures/receipt.json', import.meta.url), 'utf8'))
  const result = importReceipt(file, rows)
  assert.equal(result.rows[0].quantity,'300')
  assert.deepEqual(result.issues,['Чай: нет в списке'])
})

test('Чек: полное совпадение меняет только черновик, пропущенные строки сняты', () => {
  const result = importReceipt(receipt,rows)
  assert.equal(result.key,receipt.operation_id)
  assert.equal(result.rows[0].quantity,'300')
  assert.equal(result.rows[0].price,'42')
  assert.equal(result.rows[1].checked,false)
  assert.equal(rows[0].quantity,'500')
})
test('Дубли, неизвестное количество, отсутствующие и несовместимые позиции не зачисляются', () => {
  for (const items of [[rice,rice],[{...rice,unit:'л'}],[{...rice,quantity:null}],[{...rice,name:'Мясо'}]]) {
    const r = importReceipt({...receipt,items},rows)
    assert.equal(r.count,0)
    assert.equal(r.issues.length,items.length)
    assert.ok(r.rows.every(row => !row.checked))
  }
  assert.equal(importReceipt(receipt,[...rows,rows[0]]).count,0)
  assert.throws(() => importReceipt({items:[rice]},rows))
})
