import assert from 'node:assert/strict'
import test from 'node:test'
import { withCatalog } from '../src/lib/catalog.js'

const bases = [{
  id: 3, name: 'Молоко', category: 'Молочные', category_id: 1,
  variants: [{ id: 4, name: 'Молоко 2,5%' }, { id: 5, name: 'Молоко 3,2%' }],
}]

test('Базовый продукт доступен без указания разновидности', () => {
  const choices = withCatalog([], bases, 'мол')
  assert.deepEqual(choices.map((c) => c.name), ['Молоко', 'Молоко 2,5%', 'Молоко 3,2%'])
  assert.ok(choices.every((c) => c.id === null))
})

test('Реальный товар не дублируется одноимённой подсказкой', () => {
  const item = { id: 9, name: 'МОЛОКО 2.5%', category_id: 1, base_product_id: 3, variant_id: 4 }
  const choices = withCatalog([item], bases, 'Молоко 2,5%')
  assert.equal(choices.length, 1)
  assert.equal(choices[0].id, 9)
})
