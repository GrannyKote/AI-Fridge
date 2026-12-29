import test from 'node:test'
import assert from 'node:assert/strict'
import { parseFoodVoice, matchFoodName } from '../src/lib/foodVoice.js'
import { readyVoiceDraft } from '../src/lib/readyVoiceDraft.js'

test('Завтрак: еда и напиток относятся к одному приёму пищи', () => {
  const draft = parseFoodVoice('Сегодня на завтрак съел порцию каши, два яйца и выпил 200 мл молока.')
  assert.equal(draft.intent, 'eat')
  assert.equal(draft.slot, 'Завтрак')
  assert.deepEqual(draft.items, [
    {name:'каша', amount:1, unit:'порц'},
    {name:'яйца', amount:2, unit:'шт'},
    {name:'молоко', amount:200, unit:'мл'},
  ])
})

test('Порядок количества и названия свободный, время без указания не угадываем', () => {
  const draft = parseFoodVoice('Съели рис 100 граммов и два яблока')
  assert.equal(draft.slot, 'Любое время')
  assert.deepEqual(draft.items, [
    {name:'рис', amount:100, unit:'г'},
    {name:'яблоки', amount:2, unit:'шт'},
  ])
})

test('Для покупки доступны и список с единицами, и текст без вводных слов', () => {
  assert.deepEqual(parseFoodVoice('Сегодня мы купили два литра молока и полкило риса!'), {
    intent:'buy', slot:'Любое время', text:'два литра молока и полкило риса',
    items:[
      {name:'молоко', amount:2, unit:'л'},
      {name:'рис', amount:0.5, unit:'кг'},
    ],
  })
})

test('Списание: произнесённая порция не означает фиксированный вес', () => {
  const draft = parseFoodVoice('Выбросил порцию супа')
  assert.equal(draft.intent, 'discard')
  assert.deepEqual(draft.items, [{name:'суп', amount:1, unit:'порц'}])
})

test('Приготовление передаёт в форму ровно одно блюдо с общим весом и порцией', () => {
  for (const raw of [
    'Приготовил кашу 600 г, порция 200 г',
    'Приготовила 600 граммов каши, по 200 граммов на порцию',
    'Сварили кашу шестьсот граммов, вес порции двести граммов',
  ]) {
    const draft = parseFoodVoice(raw)
    assert.equal(draft.intent, 'prepare')
    assert.deepEqual(draft.items, [{name:'каша', amount:600, unit:'г'}])
    assert.deepEqual(readyVoiceDraft(draft.text), {name:'каша', total_g:600, serving_g:200})
  }
  const bare = parseFoodVoice('Приготовил кашу')
  assert.deepEqual(bare.items, [{name:'каша', amount:null, unit:null}])
  assert.equal(bare.text, 'каша')
  assert.throws(() => parseFoodVoice('Приготовил суп 2 л, порция 200 г'), /вес/)
  assert.throws(() => parseFoodVoice('Приготовил кашу и суп'), /одно блюдо/)
})

test('Паузы, регистр, слитные единицы, десятичная запятая и составные числа', () => {
  const draft = parseFoodVoice('Я сегодня на обед СЪЕЛ двести пятьдесят г риса, и выпил 0,25 л воды')
  assert.equal(draft.slot, 'Обед')
  assert.deepEqual(draft.items, [
    {name:'рис', amount:250, unit:'г'},
    {name:'вода', amount:0.25, unit:'л'},
  ])
  const snack = parseFoodVoice('На перекус съела яблоко 1 шт.; выпила 200мл кефира')
  assert.equal(snack.slot, 'Перекус')
  assert.deepEqual(snack.items, [
    {name:'яблоки', amount:1, unit:'шт'},
    {name:'кефир', amount:200, unit:'мл'},
  ])
  assert.equal(parseFoodVoice('Съел на ужин суп').slot, 'Ужин')
  assert.deepEqual(parseFoodVoice('Купил 0.25 кг сыра,2 яйца').items, [
    {name:'сыр', amount:0.25, unit:'кг'},
    {name:'яйца', amount:2, unit:'шт'},
  ])
})

test('Нет количества, бытовая мера или неоднозначная единица требуют уточнения', () => {
  for (const [raw, name] of [
    ['Выпил стакан молока', 'молоко'], ['Съел две тарелки супа', 'суп'],
    ['Купил два молока', 'молоко'], ['Съел сыр', 'сыр'], ['Съел рис 150', 'рис'],
    ['Съел примерно 200 г риса', 'рис'], ['Съел полтора яйца', 'яйца'],
    ['Съел полпорции каши', 'каша'], ['Съел половину порции супа', 'суп'],
    ['Съел 0 г каши', 'каша'], ['Съел 100 г 200 г хлеба', 'хлеб'],
  ]) assert.deepEqual(parseFoodVoice(raw).items, [{name, amount:null, unit:null}], raw)
})

test('Не записываем на сегодня фразы с другой или явно названной датой', () => {
  for (const raw of [
    'Вчера съел банан', 'Купил вчера молоко', 'Съел суп сегодня, а позавчера рис',
    'На завтра купил яйца', 'В понедельник съел суп', 'Съел суп 15 мая',
    'Купил рис 01.12.2026', 'Съел рис 2026-12-01', 'Съел рис два дня назад',
  ]) assert.throws(() => parseFoodVoice(raw), /сегодня/, raw)
})

test('Не смешиваем намерения, приёмы пищи и не предполагаем события', () => {
  for (const raw of [
    'Съел суп, выбросил хлеб', 'Купили рис и приготовили кашу', 'Съел рис и отложил суп',
    'На завтрак съел кашу и на обед съел суп', 'Съел суп на обед, а на ужин хлеб',
    'Съел суп, но не выпил молоко', 'Сегодня я не купил сыр', 'Может съел яйцо?',
    'Съел кашу и хочу купить хлеб', 'Съел суп или кашу', 'Хотел съесть яблоко',
    'Яблоки и рис', 'Спиши 100 г риса', 'Взял два яйца', 'Съел', 'Купил 200 г', '',
  ]) assert.throws(() => parseFoodVoice(raw), /[А-Я]/u, raw)
})

test('Поиск вариантов по словоформам, не по произвольной подстроке', () => {
  for (const [query, candidate] of [
    ['каши', 'Овсяная каша'], ['каша', 'овсяная каша'], ['овсяную кашу', 'Овсяная каша'],
    ['яиц', 'Яйца куриные'], ['яблоко', 'Яблоки'], ['молока', 'Молоко 3,2%'], ['супа', 'Суп'],
  ]) assert.equal(matchFoodName(query, candidate), true, query)
  for (const [query, candidate] of [
    ['рис', 'ирис'], ['сыр', 'сырник'], ['овсяная каша', 'рисовая каша'], ['', 'каша'], ['рис', ''],
  ]) assert.equal(matchFoodName(query, candidate), false, query)
})
