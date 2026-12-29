import test from 'node:test'
import assert from 'node:assert/strict'
import { dishDraft, searchDishes, savedFavourites } from '../src/lib/dishCatalog.js'
import { draftKey } from '../src/lib/formDraft.js'
import { dishPhoto } from '../src/lib/dishPhotos.js'

test('Исключаем по отметкам и словам, при активном фильтре аллергенов не показываем неполные данные', () => {
  const row = {name:'Салат',ingredients:[{name:'Зелёный лук'}],nutrition:{allergens:[],missing:[]}}
  const rows = [row,{...row,nutrition:{allergens:['молоко']}},{...row,nutrition:null},
    {...row,nutrition:{allergens:[],missing:['Заправка']}}]
  assert.deepEqual(searchDishes(rows,'','',{avoid:['яйца','молоко']}),[row])
  assert.deepEqual(searchDishes(rows,'','',{exclude:' чеснок, зеленый ЛУК; '}),[])
  assert.deepEqual(searchDishes(rows,'','',{exclude:'морковь'}),rows)
})

test('Фильтры совмещаются, в план переходят инструкции без ID семейного блюда', () => {
  const row = {id:10,minutes:22,difficulty:'Легко',name:'Сырники',ingredients:[],steps:['Протереть творог','Смешать']}
  const rows = [row,{...row,id:11},{...row,id:22,minutes:42}]
  assert.deepEqual(searchDishes(rows,'','',{photos:dishPhoto,minutes:30,difficulty:'Легко'}),[row])
  assert.deepEqual(searchDishes(rows,'','',{favourites:[]}),[])
  assert.deepEqual(searchDishes(rows,'','',{favourites:[11]}),[rows[1]])
  const draft = dishDraft(row,2,'2028-02-02')
  assert.equal(draft.template_id,10)
  assert.equal(draft.id,undefined)
  assert.equal(draft.instructions,row.steps.join('\n'))
})
test('Избранное раздельно по профилю и семье, повреждённые данные не мешают просмотру', () => {
  const key = (user,group) => draftKey({id:user,groups:[{id:group,data_mode:'real'}]},group,'favourites')
  globalThis.localStorage = {getItem:k => k === key(1,1) ? '[2,2,null,3]' : 'invalid'}
  try {
    assert.deepEqual(savedFavourites(key(1,1)),[2,3])
    assert.deepEqual(savedFavourites(key(1,2)),[])
    assert.deepEqual(savedFavourites(key(2,1)),[])
  } finally { delete globalThis.localStorage }
})
