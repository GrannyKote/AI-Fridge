import test from 'node:test'
import assert from 'node:assert/strict'
import { ingredientOptions } from '../src/lib/ingredientOptions.js'

test('Варианты из пригодных партий не меняют состав без выбора', () => {
  const item = {name:'Рис',unit:'г',amount:180}
  const row = {name:'Рис басмати',unit:'кг',remaining:1,best_before:'2099-06-06'}
  const rows = [row,row,{...row,name:'Рис длиннозёрный'},{...row,name:'Ирис'},
    {...row,name:'Булгур'},{...row,name:'Рис чёрный',needs_review:true},
    {...row,name:'Рис белый',best_before:null},{...row,name:'Рис бурый',unit:'мл'}]
  assert.deepEqual(ingredientOptions(item,rows,'2099-05-05').map(r => r.name),
    ['Рис басмати','Рис длиннозёрный','Булгур'])
  assert.deepEqual(ingredientOptions(item,rows,'2099-06-07'),[])
  assert.deepEqual(ingredientOptions({...item,name:'Рис длиннозерный'},rows,'2099-05-05'),
    [{name:'Рис басмати',similar:true}])
  assert.equal(item.name,'Рис')
})
