import test from 'node:test'
import assert from 'node:assert/strict'
import { familyProgress } from '../src/lib/familyProgress.js'

const base = {
  group_id: 16,
  today: '2027-01-01',
  week: { start: '2026-12-28', end: '2027-01-03', completed: 0, planned: 0 },
  lifetime: { cooked: 0, eaten: 0 },
}

function summary(cooked, eaten = 0, planned = 0, completed = 0) {
  return familyProgress({
    ...base, lifetime: { cooked, eaten }, week: { ...base.week, planned, completed },
  }, base.group_id)
}

test('Новая семья: нет фиктивных наград, пустой план не означает выполнение', () => {
  const result = summary(0)
  assert.equal(result.level, 1)
  assert.equal(result.next.threshold, 1)
  assert.equal(result.completedAll, false)
  assert.match(result.weekLabel, /нет планов/)
  assert.ok(result.rewards.every(item => !item.earned))
})

test('Граница года и понедельник: числитель и знаменатель меняются, уровни и награды остаются', () => {
  const result = summary(4, 1, 5, 2)
  assert.equal(result.weekLabel, 'План недели: готово 2 из 5')
  assert.equal(result.completedAll, false)
  const next = familyProgress({ ...base, today:'2027-01-04', lifetime:{ cooked:4, eaten:1 },
    week:{ start:'2027-01-04', end:'2027-01-10', planned:0, completed:0 } }, base.group_id)
  assert.equal(next.level, result.level)
  assert.deepEqual(next.rewards, result.rewards)
  assert.equal(next.week.completed, 0)
  assert.equal(next.completedAll, false)
  assert.equal(summary(5, 0, 5, 5).completedAll, true)
})

test('Порог уровня идёт по подтверждённым приготовлениям, отмена пересчитывает звезду', () => {
  for (const [count, level] of [[0,1],[1,2],[2,2],[3,3],[6,3],[7,4],[100,4]]) {
    const result = summary(count)
    assert.equal(result.level, level)
    assert.equal(result.rewards.filter(row => row.earned).length, level - 1)
    assert.ok(!result.next || result.next.threshold > count)
  }
  assert.equal(summary(7).name, 'Шеф')
  assert.equal(summary(7).next, null)
  assert.equal(summary(6).next.reward, 'Звезда')
  assert.equal(summary(6).rewards.find(row => row.title === 'Звезда').earned, false)
})

test('Первая отметка «Съели» даёт один цветок; вес, объём и число отметок не повышают уровень', () => {
  const first = summary(0, 1)
  assert.equal(first.flower, true)
  assert.equal(first.level, 1)
  assert.equal(first.completedAll, false)
  assert.deepEqual(first.rewards.filter(r => r.earned).map(r => r.title), ['Цветок на ложке'])
  const repeated = familyProgress({ ...base, lifetime:{ cooked:0, eaten:80 },
    eaten:{ portions:200, grams:15000 }, discarded:{ portions:400 } }, base.group_id)
  assert.deepEqual(repeated, first)
  assert.equal(summary(0, 0).flower, false)
})

test('Чужая семья, неполный ответ, неверные даты и счётчики не подменяются пустым планом', () => {
  for (const invalid of [null, {}, {...base, group_id:19}, {...base, lifetime:null},
    {...base, lifetime:{cooked:1, eaten:-1}}, {...base, lifetime:{eaten:0, cooked:'1'}},
    {...base, today:'2027-01-04'}, {...base, today:'2026-12-27'},
    {...base, week:{ ...base.week, start:'2026-12-27' }},
    {...base, week:{ ...base.week, end:'2027-01-04' }},
    {...base, week:{ ...base.week, completed:1, planned:1 }},
    {...base, week:{ ...base.week, planned:2.1 }},
    {...base, lifetime:{cooked:1,eaten:1}, week:{ ...base.week, completed:1, planned:0 }},
  ]) assert.equal(familyProgress(invalid, base.group_id), null)
})
