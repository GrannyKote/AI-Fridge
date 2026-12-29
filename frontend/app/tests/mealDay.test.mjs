import test from 'node:test'
import assert from 'node:assert/strict'
import { agenda, dayEntries } from '../src/lib/servings.js'
import { dayPlan, dayMarks } from '../src/lib/mealDay.js'

const today = '2027-01-01', tomorrow = '2027-01-02'
const meal = {id:1, name:'Каша', slot:'Завтрак', today, remaining:3, remaining_g:525,
  daily:1, serving_g:200, best_before:'2027-01-03'}

test('Три приёма, перекус и блюдо без времени; просроченное и неизвестный срок вне плана',()=>{
  const items = agenda(['Ужин','Перекус','Обед','Завтрак','Любое время'].map((slot,id)=>({...meal,id,slot}))
    .concat([{...meal,id:8,best_before:'2026-12-31'},{...meal,id:9,best_before:null}]),today)
  const entries = dayEntries(items,null,today)
  assert.equal(entries.length,5)
  const plan = dayPlan(entries,today)
  assert.deepEqual(plan.groups.map(g=>g.label),['Утро','День','Вечер','Перекус','Без времени'])
  assert.deepEqual([plan.dishes,plan.count,plan.grams],[5,5,1000])
  assert.equal(dayPlan(entries,tomorrow).count,0)
})

test('Одна кастрюля на двоих: два приёма, одно блюдо, завтра неполная порция',()=>{
  const items = agenda([{...meal,daily:2,allocations:[
    {user_id:2,daily:1,slot:'Ужин'},{user_id:1,daily:1,slot:'Завтрак'},
  ]}],today)
  const entries = dayEntries(items)
  const plan = dayPlan(entries,today)
  assert.deepEqual([plan.dishes,plan.groups.length,plan.count,plan.grams],[1,2,2,400])
  const flat = dayPlan(entries,today,false)
  assert.equal(flat.groups[0].dishes.length,1)
  assert.equal(flat.groups[0].dishes[0].grams,400)
  assert.equal(dayPlan(entries,tomorrow).grams,125)
  assert.equal(dayPlan(dayEntries(items,2),tomorrow).count,0)
  assert.equal(dayPlan(dayEntries(items,2),today).grams,200)
})

test('Еда с неизвестным весом не обнуляет и не завышает итог в граммах',()=>{
  const items = agenda([meal,{...meal,id:2,remaining_g:null,serving_g:null,daily:2}],today)
  const plan = dayPlan(dayEntries(items),today)
  assert.deepEqual([plan.dishes,plan.count,plan.grams,plan.unweighed],[2,3,200,2])
})

test('В факте только выполненные действия; общие списания не становятся личными',()=>{
  const rows = [{...meal,remaining:0,eaten_today:2,eaten_by_today:{7:1},discarded_today:1},
    {...meal,id:2,eaten_today:1,discarded_today:2}]
  assert.equal(dayMarks(rows).eaten,3)
  assert.equal(dayMarks(rows).discarded,3)
  assert.deepEqual(dayMarks(rows,7),{rows:[{id:1,name:'Каша',eaten:1,discarded:0}],eaten:1,discarded:0})
  assert.equal(dayMarks(rows,8).rows.length,0)
  assert.equal(dayPlan(dayEntries(agenda(rows,today)),today).dishes,0)
})
