import test from 'node:test'
import assert from 'node:assert/strict'
import { dayEntries, nearDeadline, project, servingInput } from '../src/lib/servings.js'

const today = '2027-02-28'
const batch = { remaining:3, remaining_g:600, daily:2, serving_g:200, today, best_before:'2027-03-01',
  allocations:[{user_id:20, slot:'Ужин', daily:1}, {user_id:10, slot:'Завтрак', daily:1}] }

test('У двух человек одна кастрюля, фильтр не умножает вес', () => {
  const p = project(batch,today)
  assert.deepEqual(p.days.map(e => e.grams),[400,200])
  assert.deepEqual(dayEntries([p]).map(e => [e.user_id,e.grams]),[[10,200],[20,200],[10,200]])
  assert.deepEqual(dayEntries([p],20).map(e=>e.slot),['Ужин'])
  assert.deepEqual(dayEntries([p],10).map(e=>e.day),[today,'2027-03-01'])
  assert.deepEqual(dayEntries([p],999),[])
})

test('Уже съеденный завтрак не занимает место ужина. Неполная порция завтра', () => {
  const p = project({...batch,remaining:2,remaining_g:325,eaten_by_today:{10:1},eaten_today:1},today)
  assert.deepEqual(dayEntries([p]).map(e=>[e.user_id,e.grams]),[[20,200],[10,125]])
  assert.deepEqual(dayEntries([project(p.row,'2027-03-01')]).map(e=>e.user_id),[10,20])
})

test('У старых общих блюд нет фиктивного назначения, фильтр сохраняет срок', () => {
  const p = project({...batch,allocations:undefined,remaining_g:null,slot:'Обед'},today)
  assert.deepEqual(dayEntries([p]).map(e=>[e.user_id,e.count,e.grams]),[[null,2,null],[null,1,null]])
  assert.deepEqual(dayEntries([p],20),[])
  assert.equal(nearDeadline('2027-03-01', today),true)
  assert.equal(nearDeadline('2027-02-27', today),false)
  const q = project({...batch,best_before:today},today)
  assert.match(q.warning,/200 г/)
  assert.equal(dayEntries([q],10).length,1)
})

test('Назначения из формы: члены семьи, сумма, ошибки и отмена распределения', () => {
  const form = new URLSearchParams({mode:'people',daily_1:1,slot_1:'Обед',daily_2:2,slot_2:'Завтрак'})
  assert.throws(()=>servingInput(form))
  form.append('person','1')
  form.append('person','2')
  assert.equal(servingInput(form).daily,3)
  assert.equal(servingInput(form).slot,'Любое время')
  assert.equal(servingInput(form).allocations[1].daily,2)
  form.set('roster_incomplete','1')
  assert.throws(()=>servingInput(form),/список участников/)
  form.delete('roster_incomplete')
  form.set('daily_2','1000')
  assert.throws(()=>servingInput(form))
  form.set('mode','family')
  assert.deepEqual(servingInput(form).allocations,[])
})

test('Суммарный вес календарей не превышает остаток при разных темпах и датах', () => {
  for (const total of [1,125,200,325,525,600,1340]) for (const a of [1,2,3]) for (const b of [1,3]) {
    const row = {...batch,remaining:Math.ceil(total/200), remaining_g:total, daily:a+b,
      allocations:[{user_id:1,daily:a,slot:'Обед'},{user_id:2,daily:b,slot:'Обед'}]}
    const p = project(row,today)
    const sum = list => list.reduce((n,e)=>n+e.grams,0)
    assert.equal(sum(dayEntries([p],1))+sum(dayEntries([p],2)),sum(p.days))
    assert.equal(sum(p.days),Math.min(total,(a+b)*2*200))
  }
})
