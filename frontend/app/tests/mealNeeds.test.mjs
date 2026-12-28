import test from 'node:test'
import assert from 'node:assert/strict'
import { mealNeeds } from '../src/lib/mealNeeds.js'

const meal = (amount, unit, name='Рис') => ({
  name:'Каша', planned_at:'2027-01-01T12:00', ingredients:[{name, unit}], amounts:[amount],
})

test('Общий ингредиент: 300 г и 0,2 кг; отменённое блюдо не учитывается', () => {
  const {needs} = mealNeeds([meal(300,'г'), meal(0.2,'кг',' рис '), {...meal(300,'г'),cancelled:true}])
  assert.equal(needs.length, 1)
  assert.equal(needs[0].total, 500)
  assert.deepEqual(needs[0].parts.map(p => p.amount), [300,200])
})

test('Нет состава, неизвестное количество и несопоставимые единицы', () => {
  const {needs,incomplete} = mealNeeds([meal(5,'г'),meal(null,'г'),meal(1,'л'),{name:'Суп'}])
  assert.deepEqual(incomplete,['Суп'])
  assert.deepEqual(needs.map(g => g.total),[null,1000])
  assert.ok(needs.every(g => g.incompatible))
})
