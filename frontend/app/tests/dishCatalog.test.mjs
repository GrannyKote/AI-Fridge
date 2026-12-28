import test from 'node:test'
import assert from 'node:assert/strict'
import { dishDraft, dishPreview, searchDishes } from '../src/lib/dishCatalog.js'

const dish = { id:34, category:'Обед', name:'Куриный плов', base_portions:2,
  ingredients:[{name:'Рис',amount:180,unit:'г'},{name:'Репчатый лук',amount:100,unit:'г'}] }

test('Поиск по составу и названию с учётом категории, пробелов и ё', () => {
  assert.deepEqual(searchDishes([dish],'  РИС   лук ','Обед'),[dish])
  assert.deepEqual(searchDishes([dish],'плов','Ужин'),[])
  assert.equal(searchDishes([{...dish,name:'Свёкла'}],'свекла','').length,1)
})
test('В план не переходит ID каталога, состав не масштабируется дважды', () => {
  assert.equal(dishPreview(dish,4)[0].amount,360)
  const draft = dishDraft(dish,4,'2027-01-01')
  assert.equal(draft.id,undefined)
  assert.equal(draft.planned_at,'2027-01-01T13:00')
  assert.equal(draft.ingredients[0].amount * draft.portions / draft.base_portions,360)
  draft.ingredients[0].amount = 100
  assert.equal(dish.ingredients[0].amount,180)
})
test('Дробная штука не округляется до покупки', () => {
  assert.equal(dishPreview({...dish,ingredients:[{name:'Яйца',amount:1,unit:'шт'}]},1)[0].amount,0.5)
})
