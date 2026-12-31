import test from 'node:test'
import assert from 'node:assert/strict'
import { placeIdOf, storageGroups, storageLabel } from '../src/lib/storagePlace.js'
import { suggestPlace } from '../src/lib/importReview.js'
import { checkoutItem } from '../src/lib/checkout.js'
import { addMenuPurchases } from '../src/lib/menuPurchases.js'

const places=['Шкаф','Холодильник','Бакалея','Морозилка','Специи'].map((name,i)=>({name,id:i+1}))
test('Старый шкаф в карточке молока не становится местом новой партии',()=>{
  for(const name of ['Молоко','  МОЛОКО  3,2%','Кефир','Яйца','Творог']) {
    assert.equal(placeIdOf(places,name,'По рецепту',1),'2')
    assert.equal(suggestPlace(name,'По рецепту',places,[{name,category:'По рецепту',storage_place_id:1}]).placeId,'2')
  }
  assert.equal(placeIdOf(places,'Сухое молоко','Молочные'),'3')
  assert.equal(placeIdOf(places,'Замороженная вишня','Фрукты'),'4')
  assert.equal(placeIdOf(places,'Молоковоз','По рецепту'),'')
  assert.equal(placeIdOf([places[0]],'Молоко','По рецепту'),'')
})
test('Овсянка с бананом: категория меню, адрес хранения и переданный ID',async()=>{
  const rows=['Овсяные хлопья','Молоко','Банан'].map(name=>({name,unit:'г',quantity:'1'}))
  const sent=[]
  await addMenuPurchases(rows,[{name:'г',id:1}],1,item=>sent.push(item))
  assert.deepEqual(sent.map(i=>i.category),['Крупы и макароны','Молочные','Фрукты'])
  assert.deepEqual(sent.map(i=>checkoutItem({...i,quantity:'1',price:'',placeId:placeIdOf(places,i.name,i.category)}).storage_place_id),[3,2,1])
  assert.match(storageLabel('Банан','Шкаф'),/корзина/)
})
test('Сводка по факту: ручной выбор, замена и пропуск некупленного',()=>{
  assert.deepEqual(storageGroups([{name:'Молоко',placeId:'2'},{name:'Кефир',placeId:'2'},
    {name:'Рыба',replacement:{name:'Минтай'},placeId:'4'},{name:'Рис',checked:false,placeId:'3'}],places),
  [{place:'Холодильник',items:'Молоко, Кефир'},{place:'Морозилка',items:'Минтай'}])
  assert.equal(checkoutItem({name:'Молоко',quantity:'1',price:'',placeId:'4'}).storage_place_id,4)
})
