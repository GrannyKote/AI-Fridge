import test from 'node:test'
import assert from 'node:assert/strict'
import { captureItems, importProblem, mergeImport, proposeLine } from '../src/lib/importReview.js'

const kefir = { id: 7, name: 'Кефир 2,5%', category: 'Молочные', unit: 'л', placeId: '3' }
const item = { name: 'КЕФ. 2.5 %', raw: 'КЕФ. 2.5 % 900 мл 80р.', quantity: 900, unit: 'мл', price: 80 }
const context = { rows: [kefir], corrections: [], products: [], places: [] }
const propose = (name, rows, extra = {}) => proposeLine({ ...item, name }, { ...context, rows, ...extra })

test('Нормализация даёт только черновик с исходником, план меняется при явном переносе', () => {
  const [input] = captureItems({ mode: 'receipt', items: [item] })
  const line = proposeLine(input, context)
  assert.equal(line.name, kefir.name)
  assert.equal(line.target, '7')
  assert.equal(line.checked, true)
  assert.equal(line.raw, item.raw)
  assert.equal(line.memoryId, 'name:кеф. 2.5 %')
  assert.equal(line.remember, false)
  assert.equal(line.unit, 'мл')
  assert.equal(line.quantity, '900')
  const [next] = mergeImport(context.rows, [line], { onlyImported: true })
  assert.equal(next.quantity, '0.9')
  assert.equal(next.price, '80')
  assert.equal(kefir.quantity, undefined)
  assert.match(importProblem({ ...line, name: item.name }, [], context.rows), /соответствие/)
})

test('Сохраняются марка, вид, сорт, процент и значимые слова', () => {
  const milk = { ...kefir, name: 'Молоко пастеризованное «Ферма‑А» 3,2%' }
  assert.equal(propose('Мол. паст. "Ферма-А" 3.2 %', [milk]).target, '7')
  for (const name of ['Молоко', 'Мол. паст. 3.2%', 'Мол. паст. «Ферма-Б» 3,2%',
    'Мол. паст. «Ферма-А» 2,5%', 'Мол. ультрапаст. «Ферма-А» 3,2%',
    'Молоко пастеризованное «Ферма-А» 3,2% без лактозы']) {
    assert.equal(propose(name, [milk]).target, '', name)
  }
  for (const [name, expected] of [['Мол.', 'Молоко'], ['Кеф.', 'Кефир 2,5%'],
    ['Кефир 2,5%', 'Кефир'], ['Твор. сырок', 'Творог'], ['Греч. хлопья', 'Гречка'],
    ['Мол. кофе', 'Молоко кофе'], ['Кефер 2,5%', 'Кефир 2,5%']]) {
    assert.equal(propose(name, [{ ...kefir, name: expected }]).checked, false)
  }
})

test('Коллизии имён, замены и повторные строки не выбираются по порядку или единицам', () => {
  const duplicate = { ...kefir, id: 8, name: 'Кеф. 2.5 %', unit: 'шт' }
  for (const rows of [[kefir, duplicate], [duplicate, kefir]]) {
    const line = propose(item.name, rows)
    assert.equal(line.target, '')
    assert.equal(line.ambiguous, true)
    assert.equal(line.checked, false)
  }
  assert.equal(propose(item.name, [{ ...kefir, replacement: true }]).target, '')
  const a = proposeLine(item, context)
  const b = propose(kefir.name, context.rows)
  assert.throws(() => mergeImport(context.rows, [a, b], {}), /Две строки/)
})

test('Расширенная подсказка не угадывает количество и размерность', () => {
  for (const fields of [{ unit: 'кг' }, { unit: 'уп' }, { unit: null }, { quantity: null },
    { quantity: -1 }, { quantity: 0 }]) {
    const line = proposeLine({ ...item, ...fields }, context)
    assert.equal(line.target, '')
    assert.equal(line.checked, false)
  }
})

test('Личная поправка имеет приоритет, для кладовой и ручного ввода нет новой привязки', () => {
  const own = { key: 'name:кеф. 2.5 %', name: 'Кефир домашний', category: 'Молочные', placeId: '' }
  const line = propose(item.name, context.rows, { corrections: [own] })
  assert.equal(line.name, own.name)
  assert.equal(line.remembered, true)
  assert.equal(line.target, '')
  assert.equal(proposeLine(item, { ...context, pantry: true }).target, '')
  assert.equal(proposeLine({ ...item, manual: true }, context).target, '')
  assert.equal(proposeLine({ barcode: '96385074' }, context).target, '')
  for (const mode of ['voice', 'product', 'appearance']) {
    const [input] = captureItems({ mode, items: [item] })
    assert.equal(proposeLine(input, context).target, '')
    assert.equal(proposeLine({ ...input, name: kefir.name }, context).target, '7')
  }
})
