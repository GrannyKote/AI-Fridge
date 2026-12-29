import test from 'node:test'
import assert from 'node:assert/strict'
import { canSaveMeal, mealScreen, recipeCopy, mealPayload } from '../src/lib/mealEditor.js'

test('До окончания обработки фото отправка формы закрыта; в запрос попадает новое фото', () => {
  const draft = {name:'Каша',portions:2}
  assert.equal(canSaveMeal(draft,false,true),false)
  const ready = {...draft,photo:'data:image/jpeg;base64,/9j/'}
  assert.equal(canSaveMeal(ready,false,false),true)
  assert.equal(mealPayload(ready).photo,ready.photo)
  assert.equal(canSaveMeal(ready,true,false),false)
  assert.equal(canSaveMeal({name:'  '},false,false),false)
})

test('Заготовка хранит общее число порций; срок копируется, но снимается независимо', () => {
  const source = {name:'Суп',ingredients:[],portions:6,cooking_days:3}
  const copy = recipeCopy(source,'2027-01-01T12:30')
  assert.equal(mealPayload(copy).cooking_days,3)
  assert.equal(mealPayload(copy).portions,6)
  copy.cooking_days = '1'
  assert.equal(mealPayload(copy).cooking_days,1)
  assert.equal(source.cooking_days,3)
  assert.equal(mealPayload({name:'Каша',portions:1}).cooking_days,undefined)
})

test('Прямой вход открывает каталог вместо календаря, выбор блюда сразу открывает форму', () => {
  const range = ['2027-01-01','2027-01-07']
  assert.equal(mealScreen(null,true,...range),'catalog')
  assert.equal(mealScreen({name:'Каша'},true,...range),'editor')
  assert.equal(mealScreen(null,false,...range),'calendar')
  assert.equal(mealScreen(null,true,'',''),'calendar')
})

test('Семейный рецепт открывается отдельной копией с фото и инструкцией', () => {
  const original = {meal_id:12,id:99,name:'Каша',portions:2,base_portions:2,planned_at:'2026-12-01T08:00',
    photo:'data:image/jpeg;base64,/9j/', instructions:'Промойте крупу.\nСварите.',template_id:7,
    ingredients:[{name:'Рис',unit:'г',amount:100}]}
  const copy = recipeCopy(original,'2027-01-05T08:00')
  assert.equal(copy.id,undefined)
  assert.equal(copy.meal_id,undefined)
  copy.ingredients[0].amount = '125'
  copy.portions = '4'
  copy.save_recipe = true
  const body = mealPayload(copy)
  assert.equal(original.ingredients[0].amount,100)
  assert.equal(body.ingredients[0].amount,125)
  assert.equal(body.portions,4)
  assert.equal(body.base_portions,2)
  assert.equal(body.photo,original.photo)
  assert.equal(body.instructions,original.instructions)
  assert.equal(body.template_id,7)
  assert.equal(body.planned_at,'2027-01-05T08:00')
  assert.equal(body.save_recipe,true)
})

test('Отправка без фото, ID или инструкции, без приватного текста импорта', () => {
  const body = mealPayload({name:' Рис ',portions:2,planned_at:'2027-01-05T18:00',
    ingredients:[{name:'Рис',amount:'',unit:'г'}],importText:'заметка',instructions:'',photo:null})
  assert.equal(body.ingredients[0].amount,null)
  assert.equal(body.name,'Рис')
  for (const field of ['photo','instructions','template_id','importText']) assert.ok(!(field in body))
})
