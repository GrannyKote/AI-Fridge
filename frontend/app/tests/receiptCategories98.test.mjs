import test from 'node:test'
import assert from 'node:assert/strict'
import { captureItems, importProblem, mergeImport, pantryImport, proposeLine } from '../src/lib/importReview.js'

const options = (...names) => names.map((name, id) => ({ id: id + 1, name }))
const categories = options('Молочные', 'Крупы и макароны', 'Яйца', 'Хлеб и выпечка', 'Мясо и рыба', 'Соусы и специи')
const context = { categories, pantry: true, rows: [], products: [], places: options('Шкаф', 'Холодильник'), corrections: [] }
const milk = { name: 'Молоко', quantity: 900, unit: 'мл', price: 81, raw: 'МОЛОКО 900 мл 81,00' }
const propose = (name, extra = {}, input = {}) => {
  const [item] = captureItems({ mode: 'receipt', items: [{ ...milk, name, ...input }] })
  return proposeLine(item, { ...context, ...extra })
}

test('Категории из действующего справочника: русские названия, сокращения, фасовка и жирность', () => {
  for (const [category, names] of [
    ['Молочные', ['Молоко', 'МОЛ. ПАСТ. 3.2 %', 'КЕФ. 2,5% 900 мл', 'СМЕТ. 15%', 'Творог 5%', 'Сыр 200 г', 'Масло сливочное 82,5%']],
    ['Крупы и макароны', ['Рис', 'Рис басмати', ' ГРЕЧ.  ', 'Крупа гречневая', 'Макароны 0,5 кг']],
    ['Яйца', ['Яйцо куриное С0', 'ЯЙЦА С1 10 шт.', 'Яйца перепелиные']],
    ['Хлеб и выпечка', ['Хлеб ржаной', 'Батон нарезной', 'Хлеб']],
    ['Мясо и рыба', ['Филе куриное', 'Сёмга', 'Индейка']],
    ['Соусы и специи', ['Перец чёрный молотый', 'Соевый соус', 'Кетчуп']],
  ]) {
    for (const name of names) {
      const line = propose(name)
      assert.equal(line.category, category, name)
      assert.equal(line.categorySource, 'receipt')
      assert.equal(line.categorySuggested, true)
      assert.equal(line.categoryAmbiguous, false)
      assert.ok(line.categoryHint.includes(category))
      assert.equal(line.name, name.trim())
      assert.equal(line.checked, false)
      assert.equal(line.target, '')
      assert.equal(line.remember, false)
    }
  }
})

test('Только точное и единственное совпадение с доступной категорией, без подстановки по подстроке', () => {
  for (const list of [undefined, [], options('молочные'), options('Молочные продукты'), options('Молочные '),
    options('Молочные', 'Молочные'), options('Сыры', 'Молоко')]) {
    const line = propose('Молоко', { categories: list })
    assert.equal(line.category, '')
    assert.equal(line.categorySuggested, false)
    assert.match(line.categoryHint, /вручную/)
  }
  assert.equal(propose('Яблоки').category, '')
  assert.equal(propose('Яблоки', { categories: options('Фрукты') }).category, 'Фрукты')
  assert.equal(propose('ОГУР.', { categories: options('Овощи и фрукты') }).category, 'Овощи и фрукты')
  assert.equal(propose('Чай зелёный', { categories: options('Напитки') }).category, 'Напитки')
  const multiple = propose('Бананы', { categories: options('Фрукты', 'Овощи и фрукты') })
  assert.equal(multiple.category, '')
  assert.equal(multiple.categoryAmbiguous, true)
})

test('Составные, неясные, непродовольственные и похожие слова требуют ручного выбора', () => {
  for (const name of ['Ирис', 'Сырники', 'Хлебцы', 'Кефирный', 'Мол.', 'Мол. кофе', 'Греч. хлопья',
    'Молоко кокосовое', 'Масло', 'Перец', 'Паста', 'Твор. сырок', 'Сырный соус', 'Корм для кошек',
    'Пакет', 'Крем для рук', 'Рис с курицей', 'Молоко + хлеб', 'Хлеб/сыр', 'Молоко и яйца']) {
    const line = propose(name)
    assert.equal(line.category, '', name)
    assert.equal(line.categorySource, '')
    assert.equal(line.categorySuggested, false)
    assert.match(line.categoryHint, /вручную/)
    assert.match(importProblem({ ...line, unknownExpiry: true }, [], [], true), /категорию/)
  }
  assert.equal(propose('Молоко + хлеб').categoryAmbiguous, true)
  assert.equal(propose('', {}, { raw: 'Молоко' }).category, '')
})

test('Ручное решение, сохранённая поправка, план и история семьи выше словаря', () => {
  const corrections = [{ key: 'name:молоко', name: 'Молоко', placeId: '1', category: 'Яйца' }]
  const products = [{ name: 'МОЛОКО', category: 'Мясо и рыба', remaining: 1 }]
  const rows = [{ id: 9, name: 'Молоко', category: 'Хлеб и выпечка', unit: 'мл' }]
  const manual = propose('Молоко', { corrections, rows, products }, { categorySource: 'manual', category: 'Соусы и специи' })
  assert.equal(manual.categorySource, 'manual')
  assert.equal(manual.category, 'Соусы и специи')
  const cleared = propose('Молоко', { corrections, products }, { categorySource: 'manual', category: '' })
  assert.equal(cleared.category, '')
  assert.equal(cleared.categorySource, 'manual')
  assert.equal(cleared.categoryHint, '')
  const saved = propose('Молоко', { corrections, products })
  assert.equal(saved.category, 'Яйца')
  assert.equal(saved.categorySource, 'memory')
  assert.equal(saved.placeId, '1')
  const planned = propose('Молоко', { rows, products, pantry: false })
  assert.equal(planned.category, 'Хлеб и выпечка')
  assert.equal(planned.categorySource, 'plan')
  assert.equal(planned.target, '9')
  assert.equal(planned.checked, true)
  const family = propose('Молоко', { products: [...products, ...products] })
  assert.equal(family.categorySource, 'family')
  assert.equal(family.category, 'Мясо и рыба')
  for (const line of [manual, saved, planned, family]) assert.equal(line.categorySuggested, false)
  for (const extra of [
    { products: [...products, { name: 'Молоко', category: 'Молочные' }] },
    { products: [{ ...products[0], needs_review: true }] },
    { corrections: [{ ...corrections[0], category: 'Старая' }] },
    { rows: [...rows, { ...rows[0], id: 10 }], pantry: false },
  ]) {
    const line = propose('Молоко', extra)
    assert.equal(line.category, '')
    assert.equal(line.categoryAmbiguous, true)
    assert.equal(line.checked, false)
  }
})

test('Словарь не работает для других режимов, ручного ввода, штрихкода и сырого текста', () => {
  for (const mode of ['voice', 'product', 'appearance', undefined]) {
    const line = proposeLine({ ...milk, captureMode: mode }, context)
    assert.equal(line.category, '')
    assert.equal(line.categoryHint, '')
  }
  assert.equal(propose('Молоко', {}, { manual: true }).category, '')
  assert.equal(propose('Молоко', {}, { barcode: '96385074' }).category, '')
  assert.equal(propose('Рис', {}, { category: 'Молочные', raw: 'Молоко' }).category, 'Крупы и макароны')
})

test('Подсказка не выбирает товар, не заполняет количество и не передаёт служебные поля', () => {
  const incomplete = propose('Молоко', {}, { quantity: null, unit: null })
  assert.equal(incomplete.quantity, '')
  assert.equal(incomplete.unit, '')
  assert.match(importProblem(incomplete, [], [], true), /количество/)
  const line = propose('Молоко')
  assert.equal(line.raw, milk.raw)
  assert.equal(line.placeId, '2')
  assert.equal(line.hint, 'По категории')
  const units = options('мл')
  assert.throws(() => pantryImport([line], units, 'draft'), /Выберите/)
  const draft = { ...line, checked: true, unknownExpiry: true }
  const [item] = pantryImport([draft], units, 'draft').items
  assert.deepEqual(item, { name: milk.name, category: 'Молочные', unit_id: 1, quantity: milk.quantity,
    price: milk.price, storage_place_id: 2, best_before: null })
  const extra = propose('Молоко', { pantry: false })
  assert.equal(extra.checked, false)
  assert.equal(extra.target, '')
  assert.match(importProblem(extra, [], []), /внеплановый/)
  const [next] = mergeImport([], [{ ...extra, checked: true, target: 'extra' }], { units, purchaseId: 42 })
  assert.deepEqual(next.extra, { purchase_id: 42, category: 'Молочные', name: milk.name, unit_id: 1 })
})
