import assert from 'node:assert/strict'
import test from 'node:test'
import { recipeIdeas } from '../src/lib/mealNeeds.js'
import { mergeMatchingProducts } from '../src/lib/pantry.js'

const p = {id:1,name:'Рис',remaining:300,unit:'г'}
const recipe = {name:'Плов',meal_id:2,base_portions:4,ingredients:[{name:'рис',amount:0.25,unit:'кг'}]}
test('Подсказка по сроку учитывает остаток и совместимость мер', () => {
  assert.equal(recipeIdeas(p,[recipe],0)[0].need,250)
  assert.equal(recipeIdeas({...p,remaining:200},[recipe],1)[0].enough,false)
  for (const change of [{remaining:0},{unit:'мл'},{needs_review:true},{name:'Рисовая мука'}])
    assert.deepEqual(recipeIdeas({...p,...change},[recipe],1),[])
  assert.deepEqual(recipeIdeas(p,[recipe],-1),[])
  for (const days of [null,undefined,NaN,Infinity]) assert.deepEqual(recipeIdeas(p,[recipe],days),[])
})
test('Сомнительная партия не исчезает при объединении', () => {
  const [merged] = mergeMatchingProducts([p,{...p,id:2,needs_review:true}])
  assert.equal(merged.needs_review,true)
  assert.deepEqual(recipeIdeas(merged,[recipe],1),[])
})
