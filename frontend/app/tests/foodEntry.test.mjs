import test from 'node:test'
import assert from 'node:assert/strict'
import { foodSources, draftFoodLine, reviewFood } from '../src/lib/foodEntry.js'

const day = '2026-12-29'
const milk = {id:1,name:'Молоко',remaining:1,unit:'л',best_before:day}
const eggs = {id:2,name:'Яйца',remaining:5,unit:'шт',best_before:'2026-12-28'}
const oats = {id:1,name:'Овсяная каша',remaining:3,serving_g:200,remaining_g:525,version:4,best_before:day}
const sources = foodSources([milk,eggs],[oats])
const make = (name,amount,unit,stock=sources)=>draftFoodLine({name,amount,unit},stock)
const check = (lines,stock=sources,action='eat',person=null)=>reviewFood(lines,stock,action,person,day)

test('Завтрак: порция готового блюда и две партии. Просрочка не запрещает запись',()=>{
  const result=check([make('каша',1,'порц'),make('яйца',2,'шт'),make('молоко',200,'мл')])
  assert.deepEqual(result.map(r=>r.item),[
    {kind:'meal',id:1,amount:1,version:4},
    {kind:'product',id:2,amount:2,unit:'шт',expected:5,best_before:eggs.best_before},
    {kind:'product',id:1,amount:0.2,unit:'л',expected:1,best_before:day},
  ])
  assert.equal(result[1].expired,true)
  assert.equal(result[2].expired,false)
})

test('Не угадываем партию и не отправляем одну дважды',()=>{
  const both=foodSources([milk,{...milk,id:7}],[])
  const line=make('молоко',1,'л',both)
  assert.equal(line.key,'')
  assert.ok(check([line],both)[0].error)
  const second={...line,key:'product:7'}
  assert.ok(check([second,{...second}],both).every(r=>r.error))
  assert.ok(check([make('ананас',1,'шт')])[0].error)
})

test('Последняя порция может быть меньше. Не округлять произвольный вес до порции',()=>{
  const grams=n=>check([make('каша',n,'г')])[0]
  assert.equal(grams(400).item.amount,2)
  assert.equal(grams(525).item.amount,3)
  assert.ok(grams(500).error)
  assert.ok(grams(600).error)
  assert.ok(check([make('каша',1.5,'порц')])[0].error)
  assert.ok(check([make('каша',200,'мл')])[0].error)
})

test('Участник личного плана, срок и списание отходов проверяются отдельно',()=>{
  const personal=foodSources([],[{...oats,allocations:[{user_id:2}],best_before:'2026-12-28'}])
  const line=make('каша',1,'порц',personal)
  assert.ok(check([line],personal,'eat',3)[0].error)
  assert.equal(check([line],personal,'eat',2)[0].expired,true)
  assert.ok(check([line],personal,'discard')[0].item)
  const unknown=foodSources([{...milk,best_before:null}],[])
  const item=make('молоко',1,'л',unknown)
  assert.ok(check([item],unknown)[0].error)
  assert.ok(check([item],unknown,'discard')[0].item)
})

test('Не угадывать бытовую меру, не менять размерность и не превышать остаток',()=>{
  for (const line of [make('молоко',1,'стакан'),make('молоко',1,'г'),make('молоко',null,null),
    make('молоко',1001,'мл'),make('яйца',0.5,'шт'),make('яйца',-1,'шт')])
    assert.ok(check([line])[0].error)
  assert.equal(check([make('молоко','0,5','л')])[0].item.amount,0.5)
})
