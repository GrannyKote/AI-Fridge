import test from 'node:test'
import assert from 'node:assert/strict'
import { agenda, familyDay, project, servingInput } from '../src/lib/servings.js'

const today = '2026-12-31'
const batch = { remaining: 3, remaining_g: 600, serving_g: 200, daily: 1, initial: 3,
  start_day: today, today, best_before: '2027-01-02' }

test('Каша: 600 г на три дня, без автоматического списания', () => {
  const p = project(batch, today)
  assert.deepEqual(p.days.map(d => [d.day,d.grams]), [[today,200],['2027-01-01',200],['2027-01-02',200]])
  assert.equal(p.warning, '')
  assert.equal(batch.remaining_g, 600)
  assert.equal(familyDay(new Date('2026-12-31T22:30:00Z')), '2027-01-01')
})

test('После отметки план начинается завтра; новый день не наследует счётчик', () => {
  const row = { ...batch, remaining: 2, remaining_g: 400, eaten_today: 1 }
  assert.deepEqual(project(row,today).days.map(d=>d.day), ['2027-01-01','2027-01-02'])
  assert.equal(project(row,'2027-01-01').days[0].day, '2027-01-01')
  assert.deepEqual(project({ ...row, remaining: 0 },today).days, [])
})

test('Неполная порция и разный темп для семьи', () => {
  const row = { ...batch, remaining_g: 525, daily: 2 }
  assert.deepEqual(project(row,today).days.map(d=>d.grams), [400,125])
  assert.deepEqual(project({ ...row, remaining_g: null },today).days.map(d=>d.count), [2,1])
})

test('Риск, пропуск и истечение срока: блюдо не планируется после предельной даты', () => {
  assert.match(project(batch,'2027-01-01').warning,/200 г/)
  assert.match(project({ ...batch, best_before:'2027-01-15' },'2027-01-01').warning,/больше/)
  assert.match(project({ ...batch, remaining:1, remaining_g:150, best_before:today },today).warning,/сегодня/)
  const rows = agenda([batch, { ...batch, best_before: null }, { ...batch, best_before:'2026-12-30' }], today)
  assert.deepEqual(rows.map(r => r.days.length), [0,0,3])
  assert.match(rows[0].warning,/истёк/)
})

test('Форма проверяет пару весов и сохраняет введённую дату', () => {
  const form = new URLSearchParams({total_g:'600', best_before:today, daily:'1', slot:'Завтрак'})
  assert.throws(()=>servingInput(form))
  form.set('serving_g','200')
  assert.deepEqual(servingInput(form), {total_g:600, serving_g:200, best_before:today, daily:1, slot:'Завтрак'})
})
