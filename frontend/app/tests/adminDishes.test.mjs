import test from 'node:test'
import assert from 'node:assert/strict'
import { dishForm, dishPayload, filterDishes } from '../src/lib/adminDishes.js'
import { searchDishes } from '../src/lib/dishCatalog.js'
import { thumbnail } from '../src/lib/dishThumbnail.js'

function example() {
  return {...dishForm(), name:' Рис ', ingredients:[{name:'Рис', amount:'75.5', unit:'г'}],
    base_portions:'3', yield_g:'210', steps:'Промыть\n\n Сварить ', allergens:['соя']}
}

test('Черновик передаёт числа и отдельные шаги, не меняя снимок публикации', () => {
  const data = dishPayload(example())
  assert.equal(data.name,'Рис')
  assert.equal(data.ingredients[0].amount,75.5)
  assert.equal(data.base_portions,3)
  assert.equal(data.yield_g,210)
  assert.deepEqual(data.steps,['Промыть','Сварить'])
  assert.deepEqual(dishPayload(dishForm(data)),data)
  const copy = dishForm(data)
  copy.ingredients[0].amount = 50
  copy.allergens.pop()
  assert.equal(data.ingredients[0].amount,75.5)
  assert.deepEqual(data.allergens,['соя'])
  assert.equal(dishPayload({...copy, yield_g:''}).yield_g,null)
})

test('Ручной ввод КБЖУ требует все значения и источник; ноль допустим', () => {
  const data = {...example(), per_portion:{kcal:'100', fat:'0', protein:'2', carbs:'23'}}
  assert.throws(() => dishPayload(data), /источник/)
  data.nutrition_source = 'Карта рецепта'
  assert.equal(dishPayload(data).per_portion.fat,0)
  data.per_portion.fat = ''
  assert.throws(() => dishPayload(data), /четыре/)
})

test('Объединение дубликатов, поиск по этапу и по категории', () => {
  const form = example()
  form.ingredients.push({name:' рис ', amount:25, unit:'г'})
  assert.throws(() => dishPayload(form), /повторяющиеся/)
  const rows = [{name:'Свёкла',category:'Обед',stage:'draft'},
    {name:'Рис',category:'Обед',stage:'review'}]
  assert.deepEqual(filterDishes(rows,'свек',''),[rows[0]])
  assert.deepEqual(filterDishes(rows,'ОБЕД','review'),[rows[1]])
})

test('Фильтр фото учитывает версию: старую иллюстрацию нельзя подставлять в новую', () => {
  const rows = [{...example(),id:1,version:2},{...example(),id:2,version:1,has_photo:true}]
  assert.deepEqual(searchDishes(rows,'','',{photos:id => id === 1}),[rows[1]])
})

test('Ограничения типа и размера применяются до создания миниатюры', async () => {
  await assert.rejects(thumbnail({type:'image/jpeg',size:8*1024*1024+1}),/8 МБ/)
  await assert.rejects(thumbnail({type:'image/svg+xml',size:100}),/JPEG/)
})
