import assert from 'node:assert/strict'
import test from 'node:test'
import { planWeek, rankDishes } from '../src/lib/weeklyPlanner.js'

const start = '2028-02-28'
const next = '2028-02-29'
const after = '2028-03-01'
const options = {start, today: start, portions: 2}
const ingredient = (name, amount, unit = 'г') => ({name, amount, unit})
const dish = (id, ...ingredients) => ({
  id, name: 'Блюдо ' + id, category: 'Ужин', minutes: 20, difficulty: 'Легко',
  base_portions: 2, nutrition: {allergens: [], missing: []}, ingredients,
})
const lot = (id, name, remaining, best_before = '2028-04-30', unit = 'г') =>
  ({id, name, remaining, best_before, unit})
const rice = dish(1, ingredient('Рис', 150))
const peas = dish(2, ingredient('Горох', 100))

test('Замены для второго дня не включают съеденный или просроченный запас', () => {
  const oats = dish(3, ingredient('Овёс', 50))
  const stock = [lot(1,'Рис',150),lot(2,'Горох',100,start),lot(3,'Овёс',100)]
  const week = planWeek([rice,peas,oats],stock,{...options,days:2,readyOnly:true,picks:{[start]:1}})
  assert.deepEqual(week.entries[0].alternatives.map(d=>d.id).sort(),[2,3])
  assert.equal(week.entries[1].dish.id,3)
  assert.deepEqual(week.entries[1].alternatives,[])
})

test('Сравнение вариантов независимо, сначала ближайший срок; исходные партии не меняются', () => {
  const stock = [lot(1, 'рис', 1, '2028-03-20', 'кг'), lot(2, ' РИС ', 50, start), lot(3, 'Горох', 100)]
  const snapshot = structuredClone(stock)
  const dishes = [peas, rice, dish(3, ingredient('Рис', 120))]
  const results = rankDishes(dishes, stock, options)
  assert.deepEqual(results.map(r => r.dish.id), [1, 3, 2])
  assert.deepEqual(results[0].used.map(i => [i.id, i.amount]), [[2, 50], [1, 100]])
  assert.deepEqual(results[1].used.map(i => [i.id, i.amount]), [[2, 50], [1, 70]])
  assert.equal(results[0].coverage, 1)
  assert.equal(results[0].cost, 0)
  assert.match(results[0].reasons.join(' '), /истекает срок/)
  assert.deepEqual(stock, snapshot)
})

test('Без срока, испорченное, неверное, неподтверждённое и закрытое не считаются запасом', () => {
  const changes = [
    ...[null, undefined, '', '2028-02-27', '2028-02-30', 'неизвестно'].map(best_before => ({best_before})),
    {unit: 'мл'}, {unit: 'шт'}, {name: 'Рис басмати'}, {remaining: NaN}, {remaining: 0},
    {remaining: -1}, {remaining: Infinity}, {is_wasted: true}, {needs_review: true},
    {is_over: true}, {is_deleted: true}, {is_consumed: true},
  ]
  const stock = changes.map((patch, n) => ({...lot(n, 'Рис', 150), ...patch}))
  const [entry] = rankDishes([rice], stock, options)
  assert.deepEqual(entry.used, [])
  assert.deepEqual(entry.missing, rice.ingredients)
  assert.equal(entry.cost, null)
  assert.equal(entry.ready, false)
  assert.deepEqual(rankDishes([rice], stock, {...options, readyOnly: true}), [])
})

test('Масса, объём и штуки раздельны, повторяющиеся ингредиенты суммируются до распределения', () => {
  const soup = dish(4, ingredient('Рис', 0.1, 'кг'), ingredient(' рис ', 50),
    ingredient('Молоко', 0.2, 'л'), ingredient('Яйца', 1, 'шт'))
  const row = lot(1, 'Рис', 100)
  const stock = [row, {...row}, lot(2, 'Молоко', 200, next, 'мл'), lot(3, 'Яйца', 5, next, 'г')]
  const [entry] = rankDishes([soup], stock, options)
  assert.deepEqual(entry.missing, [ingredient('Рис', 50), ingredient('Яйца', 1, 'шт')])
  assert.ok(Math.abs(entry.coverage - (100 / 150 + 1 + 0) / 3) < 1e-10)
  assert.equal(entry.used.length, 2)
})

test('Порог партии действует в день готовки; за пределами порога нет срочной рекомендации', () => {
  const stock = [{...lot(1, 'Рис', 150, next), first_reminder_days: 0}]
  const config = {...options, expiringOnly: true}
  assert.deepEqual(rankDishes([rice], stock, config), [])
  const week = planWeek([rice], stock, {...config, days: 3})
  assert.deepEqual(week.entries.map(e => e.date), [next])
  assert.equal(week.entries[0].expiring[0].best_before, next)
  assert.ok(week.warnings.length)
})

test('Ограничения семьи объединяются, неполные аллергены не проходят, лайки не обходят запреты', () => {
  const milk = {...dish(3, ingredient('Йогурт', 120)), nutrition: {allergens: ['молоко']}}
  const unknown = {...rice, id: 4, nutrition: {allergens: [], missing: ['Рис']}}
  const onion = dish(5, ingredient('Зелёный лук', 10))
  const members = [{preferences: ['гоРох', 'Йогурт'], exclusions: [' зеленый   ЛУК ']}, {allergens: ['МОЛОКО']}]
  const rows = [rice, milk, unknown, onion, peas, {...rice, id: 6, nutrition: null}]
  const ranked = rankDishes(rows, [], {...options, members, favourites: [3]})
  assert.deepEqual(ranked.map(e => e.dish.id), [2, 1])
  assert.match(ranked[0].reasons.join(' '), /предпочтения семьи/)
  const week = planWeek(rows, [], {...options, members, picks: {[start]: 3}, days: 1})
  assert.equal(week.entries[0].dish.id, 2)
  assert.match(week.warnings.join(' '), /недоступно/)
})

test('Ограничения каталога сочетаются; неизвестные количества не становятся нулём', () => {
  const rows = [rice, peas, {...peas, minutes: 25}, {...peas, difficulty: 'Средне'},
    {...peas, category: 'Обед'}, dish(7), dish(8, ingredient('Яйца', null, 'шт')),
    dish(9, ingredient('Соль', 1, 'ложка')), {...peas, base_portions: 0}]
  const config = {...options, category: 'Ужин', minutes: '20', difficulty: 'Легко', exclude: 'Рис; чеснок'}
  assert.deepEqual(rankDishes(rows, [], config).map(e => e.dish), [peas])
  assert.equal(rankDishes([peas, rice], [], {...options, favourites: [1]})[0].dish.id, 1)
})

test('Запас один на неделю; к дате очередной готовки просроченное не используется', () => {
  const stock = [lot(1, 'Рис', 200, start), lot(2, 'Рис', 120, next)]
  const snapshot = structuredClone(stock)
  const week = planWeek([rice], stock, {...options, days: 3})
  assert.deepEqual(week.entries.map(e => e.date), [start, next, after])
  assert.deepEqual(week.entries.map(e => e.used.map(i => i.amount)), [[150], [120], []])
  assert.deepEqual(week.missing, [ingredient('Рис', 180)])
  assert.deepEqual(stock, snapshot)
  assert.deepEqual(planWeek([rice], stock, {...options, days: 3}), week)
})

test('Готовка на три дня: 3 + 3 + 1, доли штуки не округляются, остаток не расходуется дважды', () => {
  const eggs = dish(1, ingredient('Яйца', 1, 'шт'))
  const week = planWeek([eggs], [lot(1, 'Яйца', 2, after, 'шт')],
    {...options, batchDays: 3, portions: 1})
  assert.deepEqual(week.entries.map(e => [e.date, e.days, e.portions]), [
    [start, 3, 3], ['2028-03-02', 3, 3], ['2028-03-05', 1, 1],
  ])
  assert.deepEqual(week.missing, [ingredient('Яйца', 2, 'шт')])
  assert.equal(week.entries[0].used[0].amount, 1.5)
})

test('Ручная замена пересчитывает оставшиеся партии, стоимость и список докупки', () => {
  const stock = [{...lot(1, 'Рис', 150), price: 80, quantity: 300}]
  const config = {...options, days: 2, picks: {[start]: 1, [next]: '1'}}
  const fixed = planWeek([rice, peas], stock, config)
  assert.equal(fixed.entries[0].ready, true)
  assert.equal(fixed.entries[1].ready, false)
  assert.equal(fixed.cost, 40)
  const edited = planWeek([rice, peas], stock, {...config, picks: {[start]: 2, [next]: 1}})
  assert.equal(edited.entries[1].ready, true)
  assert.deepEqual(edited.missing, peas.ingredients)
  assert.equal(edited.cost, null)
})

test('Лимит на докупку: размерность цен, последняя цена партии и неполные оценки', () => {
  const rows = [rice, peas, dish(3, ingredient('Творог', 100))]
  const stock = [{...lot(1, 'Рис', 0), quantity: 100, price: 1},
    {...lot(2, 'Рис', 50), quantity: 200, price: 80}]
  const config = {...options, days: 1, budget: 25, prices: [ingredient('Творог', 1), {name: 'Горох', unit: 'кг', price: 200}]}
  const result = rankDishes(rows, stock, config)
  assert.deepEqual(result.map(e => e.cost), [20, 40, null])
  assert.equal(planWeek(rows, stock, config).overBudget, false)
  const high = planWeek(rows, stock, {...config, picks: {[start]: 1}})
  assert.equal(high.overBudget, true)
  assert.match(high.warnings.join(' '), /превышает бюджет/)
  const unknown = planWeek(rows, stock, {...config, picks: {[start]: 3}})
  assert.equal(unknown.overBudget, null)
  assert.equal(unknown.cost, null)
  assert.ok(unknown.warnings.length)
})

test('Цена всего блюда применима только к полной докупке, не к недостающей части', () => {
  const recipe = {...rice, cost: {per_portion: 42.5}}
  const config = {...options, budget: 0, portions: 4, days: 2}
  const full = planWeek([recipe], [], config)
  assert.equal(full.cost, 340)
  assert.equal(full.overBudget, true)
  const partial = planWeek([recipe], [lot(1, 'Рис', 120)], config)
  assert.equal(partial.cost, null)
  assert.equal(partial.overBudget, null)
  assert.equal(planWeek([rice], [lot(1, 'Рис', 1000)], config).cost, 0)
})

test('Без вариантов нет ложной бесплатной недели; неверные диапазоны не формируют записи', () => {
  for (const patch of [{days: 0}, {days: 8}, {batchDays: 4}, {start: '2028-02-31'},
    {portions: 0}, {portions: 600, batchDays: 2}, {readyOnly: true}]) {
    const result = planWeek([rice], [], {...options, ...patch})
    assert.deepEqual(result.entries, [])
    assert.equal(result.cost, null)
    assert.equal(result.overBudget, null)
    assert.ok(result.warnings.length)
  }
})

test('Разные товары с одинаковой подписью не суммируются до разрешения неоднозначности', () => {
  const stock = [{...lot(1, 'Рис', 200, start), product_id: 10},
    {...lot(2, 'РИС', 0.2, next, 'кг'), product_id: 20}]
  const [entry] = rankDishes([rice], stock, options)
  assert.equal(entry.ready, false)
  assert.match(entry.reasons.join(' '), /одноимённые/)
  assert.deepEqual(entry.used, [])
  const week = planWeek([rice], stock, {...options, days: 2, readyOnly: true})
  assert.deepEqual(week.entries.map(e => e.date), [next])
  assert.equal(week.entries[0].used[0].id, 2)
})

test('Дата в прошлом не возвращает уже непригодные продукты в расчёт', () => {
  const stock = [lot(1, 'Рис', 500, start)]
  const config = {...options, today: next}
  assert.deepEqual(rankDishes([rice], stock, config), [])
  assert.equal(planWeek([rice], stock, config).entries.length, 0)
})

test('При равной оценке сначала выбираются блюда с разной основой', () => {
  const similar = dish(3, ingredient('РИС', 100), ingredient('Морковь', 80))
  const varied = dish(4, ingredient('Гречка', 100), ingredient('Морковь', 80))
  const result = planWeek([rice, similar, varied], [], {...options, days: 3})
  assert.deepEqual(result.entries.map(e => e.dish.id), [1, 4, 3])
})
