import test from 'node:test'
import assert from 'node:assert/strict'
import { clearFilters, filteredProducts } from '../src/lib/pantryFilters.js'

test('Поиск по бренду и оба фильтра применяются вместе, сброс возвращает все партии', () => {
  const row = {name:'Рис', brand:'Зерно', category_id:2, storage_place_id:1}
  const products = [row,{...row,storage_place_id:3},{...row,category_id:5},{...row,brand:null}]
  assert.deepEqual(filteredProducts(products,{query:' ЗЕР ',category:2,place:1}),[row])
  assert.deepEqual(filteredProducts(products,clearFilters),products)
})
