import test from 'node:test'
import assert from 'node:assert/strict'
import { mealNeeds, shortage, purchaseDraft } from '../src/lib/mealNeeds.js'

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
test('500 г минус 200 г, ноль, избыток и неизвестный запас', () => {
  const [g] = mealNeeds([meal(300,'г'), meal(0.2,'кг')]).needs
  const calc = patch => shortage(g, {state:'confirmed', amount:200, best_before:'2027-01-01', ...patch}, '2026-12-31')
  assert.deepEqual(calc({}), {used:200, missing:300})
  assert.equal(calc({amount:0,best_before:null}).missing,500)
  assert.equal(calc({amount:600}).missing,0)
  for (const patch of [{state:'unknown'},{state:'stale'},{changed:true},{best_before:null}])
    assert.ok(calc(patch).reason)
})

test('Срок покрывает только первое блюдо, остаток не вычитается дважды', () => {
  const [g] = mealNeeds([meal(100,'г'), {...meal(200,'г'),planned_at:'2027-01-03T12:00'}]).needs
  const stock = {state:'confirmed', amount:250, best_before:'2027-01-02'}
  assert.deepEqual(shortage(g,stock,'2027-01-01'), {used:100, missing:200})
  assert.equal(shortage(g,stock,'2027-01-03').missing,300)
})
test('Дефицит переносит обе версии блюд в редактируемую покупку', () => {
  const [g] = mealNeeds([{...meal(300,'г'),id:7,version:1},{...meal(200,'г'),id:8,version:3}]).needs
  const draft = purchaseDraft(g,300)
  assert.equal(draft.quantity,'300')
  assert.deepEqual(draft.source, {ingredient:'Рис',unit:'г',versions:{7:1,8:3}})
})
test('Приготовленное блюдо больше не требует покупки', () => {
  assert.deepEqual(mealNeeds([{...meal(300,'г'), cooked:true}]).needs, [])
})
