import test from 'node:test'
import assert from 'node:assert/strict'
import { sellerDraft, reviewDelivery } from '../src/lib/delivery.js'

const rows = [{id:51, name:'Рис', unit:'г', quantity:500, needed:500, author:'login'},
  {id:52,name:'Чай',unit:'шт',quantity:1,needed:1}]
test('Только подтверждённая часть, без контактов, с постоянным ключом', () => {
  const input = sellerDraft(rows)
  assert.equal(JSON.stringify(input).includes('login'),false)
  assert.equal(reviewDelivery(input,rows).count,0)
  Object.assign(input.items[0], {status:'delivered', quantity:300, package:{kind:'bag',count:2,size:150,unit:'г'}})
  const result = reviewDelivery(input,rows)
  assert.equal(result.rows[0].quantity,'300')
  assert.equal(result.rows[1].checked,false)
  assert.equal(reviewDelivery(input,rows).key,result.key)
  input.items[0].package.size = 250
  assert.equal(reviewDelivery(input,rows).count,0)
})
test('Не переносить ответ на новую строку после правки или докупки', () => {
  const input = sellerDraft(rows)
  assert.throws(() => reviewDelivery(input,[{...rows[0],id:63},rows[1]]))
  input.items.push(input.items[0])
  assert.throws(() => reviewDelivery(input,rows))
})
