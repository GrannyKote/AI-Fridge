import test from 'node:test'
import assert from 'node:assert/strict'
import { participantKey, plannerOptions, weekCommand, weekPrice } from '../src/lib/weeklyReview.js'
import { planWeek } from '../src/lib/weeklyPlanner.js'

const members = [{user_id:1,allergens:['Яйца'],exclusions:['лук','сыр']},{user_id:2,preferences:['Каша']}]
const settings = {start:'2026-12-31',people:[1,2],portions:'4',batchDays:'2',budget:'100'}
const entry = {dish:{id:7,name:'Суп',category:'Обед',ingredients:[]},portions:8,days:2,date:'2027-01-02'}

test('Недельное меню: число порций независимо от участников, ограничения всех выбранных', () => {
  const options = plannerOptions(settings,members,[7])
  assert.deepEqual(options.members,members)
  assert.equal(options.portions,4)
  assert.equal(options.batchDays,2)
  assert.equal(options.budget,100)
  assert.deepEqual(plannerOptions({...settings,people:[2]},members,[]).members,[members[1]])
  assert.throws(() => plannerOptions({...settings,people:[]},members,[]))
  assert.throws(() => plannerOptions({...settings,portions:0},members,[]))
  assert.equal(participantKey(members),participantKey([...members].reverse()))
  assert.notEqual(participantKey(members),participantKey([{...members[0],allergens:[]},members[1]]))
})

test('Одна заготовка = одно приготовление: сервер получает число порций без повторного умножения', () => {
  const preview = weekCommand(settings.start,[entry])
  assert.deepEqual(preview,{action:'preview',start:settings.start,entries:[
    {template_id:7,portions:8,days:2,planned_at:'2027-01-02T13:00'}]})
  for (const action of ['save','shop']) {
    assert.throws(() => weekCommand(settings.start,[entry],action))
    assert.deepEqual(weekCommand(settings.start,[entry],action,'r1'),{...preview,action,revision:'r1'})
  }
  assert.throws(() => weekCommand(settings.start,[]))
})

test('Неизвестные цены не дают обещания уложиться в бюджет', () => {
  assert.match(weekPrice(null,200),/недостаточно/)
  assert.match(weekPrice(250,200),/превышение на 50/)
  assert.match(weekPrice(0,200),/0 ₽/)
  assert.match(weekPrice(20,0),/превышение на 20/)
})

test('Ограничения и ID участников согласованы между автоподбором, сверкой и обоими действиями', () => {
  const one = {...settings,people:[2]}
  const dishes = [{...entry.dish,base_portions:2,ingredients:[{name:'Лук',amount:1,unit:'шт'}]}]
  assert.equal(planWeek(dishes,[],{...plannerOptions(settings,members,[]),today:settings.start}).entries.length,0)
  const plan = planWeek(dishes,[],{...plannerOptions(one,members,[]),today:one.start})
  assert.deepEqual(plan.entries.map(e => e.portions),[8,8,8,4])
  for (const action of ['preview','shop','save']) {
    const command = weekCommand(one.start,plan.entries,action,'r2',one.people)
    assert.deepEqual(command.member_ids,[2])
    assert.deepEqual(command.entries.map(e => e.days),[2,2,2,1])
    assert.equal(command.revision,action === 'preview' ? undefined : 'r2')
  }
  assert.throws(() => weekCommand(one.start,plan.entries,'preview',undefined,[]))
})
