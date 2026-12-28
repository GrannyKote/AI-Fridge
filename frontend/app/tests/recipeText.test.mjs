import test from 'node:test'
import assert from 'node:assert/strict'
import { recipeText } from '../src/lib/recipeText.js'

test('Рецепт: меры с двух сторон и отделение инструкций', () => {
  const r = recipeText('На 4 порции\nРис — 300 г\n0,5 л молока\nСоль по вкусу\nПриготовление:\nВода 100 мл')
  assert.equal(r.base_portions,4)
  assert.deepEqual(r.ingredients,[{name:'Рис',amount:300,unit:'г'},{name:'молока',amount:0.5,unit:'л'}])
  assert.deepEqual(r.skipped,['Соль по вкусу'])
})

test('Не придумывать количества, порции и перевод ложек в граммы', () => {
  const r = recipeText('Порций: 3\nНа 2 порции\nРис 0 г\nМука 2 ложки\nСыр 25-50 г')
  assert.equal(r.base_portions,'')
  assert.equal(r.ingredients.length,0)
  assert.equal(r.skipped.length,3)
})
