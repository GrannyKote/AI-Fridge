import assert from 'node:assert/strict'
import test from 'node:test'
import { packagePayload, packageTotal, receiptPackage } from '../src/lib/packages.js'
import { mergeMatchingProducts } from '../src/lib/pantry.js'

test('Две бутылки по 930 мл, две пачки по 250 г', () => {
  const pack = { count: '2', size: '930', unit: 'мл' }
  assert.equal(packageTotal(pack), '1860')
  assert.equal(packageTotal(pack, 'л'), '1.86')
  assert.equal(packageTotal({ count: '2', size: '250', unit: 'г' }, 'кг'), '0.5')
  assert.equal(packageTotal({ count: '3', size: '0,1', unit: 'кг' }, 'г'), '300')
})

test('Количество из чека умножается только один раз', () => {
  const pack = receiptPackage({ count: 2, quantity: 1000, base_unit: 'мл' })
  assert.deepEqual(packagePayload(pack), { kind: 'pack', count: 2, size: '500', unit: 'мл' })
  assert.equal(packageTotal(pack), '1000')
})

test('Нельзя смешивать единицы и задавать неполные упаковки', () => {
  assert.equal(packageTotal({ count: '2', size: '250', unit: 'г' }, 'л'), '')
  assert.equal(packageTotal({ count: '1,5', size: '250', unit: 'г' }), '')
  assert.equal(packageTotal({ count: '1', size: '0.5', unit: 'шт' }), '')
})

test('Упакованные партии и бренды не сливаются, старые партии объединяются', () => {
  const apple = { name: 'Яблоки', quantity: 300, product_id: 1 }
  const rows = [{ ...apple, id: 1 }, { ...apple, id: 2 }]
  assert.equal(mergeMatchingProducts(rows).length, 1)
  assert.equal(mergeMatchingProducts(rows.map((r) => ({ ...r, brand: String(r.id) }))).length, 2)
  assert.equal(mergeMatchingProducts(rows.map((r) => ({ ...r, package: { id: 1 } }))).length, 2)
})
