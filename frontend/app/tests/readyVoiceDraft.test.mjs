import assert from 'node:assert/strict'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'
import { readyVoiceDraft } from '../src/lib/readyVoiceDraft.js'
import { startVoice } from '../src/lib/voiceInput.js'

const example = 'Овсяная каша, 600 граммов, порция 200'
const expected = {name:'Овсяная каша', total_g:600, serving_g:200}

test('9.5.G: передаём ровно название и два веса, не назначаем дату или приёмы пищи', () => {
  for (const text of [example, 'Овсяная каша 600г порция 200г.',
    'Овсяная каша, шестьсот граммов, порция двести',
    'Овсяная каша, вес блюда 0,6 кг, вес порции 0.2 кг',
    'Овсяная каша всего 600 гр. по 200 г']) {
    assert.deepEqual(readyVoiceDraft(text), expected)
  }
  assert.deepEqual(readyVoiceDraft('Суп с рисом и курицей, полтора килограмма по двести пятьдесят граммов'),
    {name:'Суп с рисом и курицей', total_g:1500, serving_g:250})
  assert.deepEqual(readyVoiceDraft('Борщ 1,005 кг на порцию 300 г'),
    {name:'Борщ', total_g:1005, serving_g:300})
})

test('Неясная мера, объём, лишний вес и сроки требуют ручного исправления', () => {
  for (const text of ['Суп 600 порция 200', 'Суп 600 порция 200 г', 'Суп 600 мл порция 200',
    'Суп 1 кг порция 200', 'Суп 600 г порция 200 мл', 'Рис 2 упаковки порция 100 г',
    'Рис 600 г 500 г порция 200', 'Рис 600 г порция 200 порция 100',
    'Борщ 500 г порция 100 г до завтра', 'Суп 300 г, салат 500 г, порция 100',
    '600 граммов порция 200', 'Каша', '', 'а'.repeat(121) + ' 500 г порция 100'])
    assert.throws(() => readyVoiceDraft(text), Error, text)
})

test('Допустимы только целые граммы в пределах формы и не более 1000 порций', () => {
  for (const text of ['Суп 0 г порция 10', 'Суп -500 г порция 200', 'Рис 1,2 г порция 1',
    'Каша 600 г порция 0', 'Каша 1001 г порция 1', 'Каша 1000001 г порция 2000',
    'Суп 200000 г порция 100001 г'])
    assert.throws(() => readyVoiceDraft(text), Error, text)
  assert.equal(readyVoiceDraft('Каша 1000 г порция 1').total_g, 1000)
})

test('Разрешение и отмена на заглушке: поздние результаты не меняют черновик, текст доступен', t => {
  let engine
  const drafts = [], errors = []
  globalThis.SpeechRecognition = class {
    start() { engine = this }
    abort() { this.onend() }
  }
  t.after(() => { delete globalThis.SpeechRecognition })
  const events = {onText:value => drafts.push(readyVoiceDraft(value)), onError:err => errors.push(err), onEnd() {}}
  const result = {results:[[{transcript:example}]]}
  const cancel = startVoice(events)
  cancel()
  engine.onresult(result)
  startVoice(events)
  engine.onerror({error:'not-allowed'})
  engine.onresult(result)
  assert.match(errors[0], /вручную/)
  assert.deepEqual(drafts, [])
  assert.deepEqual(readyVoiceDraft(example), expected)
  startVoice(events)
  engine.onresult(result)
  assert.deepEqual(drafts, [expected])
})

test('Ручной ввод и предпросмотр работают без сети и микрофона, кнопки не отправляют форму', async t => {
  const requests = t.mock.method(globalThis,'fetch', () => assert.fail('Сетевой запрос'))
  const vite = await createServer({
    configFile:false, envDir:false, appType:'custom', cacheDir:join(tmpdir(),'pd-ready-voice'),
    server:{middlewareMode:true, hmr:false, ws:false}, optimizeDeps:{noDiscovery:true,include:[]},
    oxc:{jsx:{runtime:'automatic'}},
  })
  try {
    const {ReadyVoiceDraft, ReadyVoicePreview} = await vite.ssrLoadModule('/src/components/ReadyVoiceDraft.jsx')
    const render = () => renderToStaticMarkup(h(ReadyVoiceDraft,{onDraft:() => assert.fail('Автоперенос')}))
    assert.match(render(), /Введите фразу вручную/)
    assert.match(render(), /<textarea/)
    assert.doesNotMatch(render(), /Продиктовать|<form|name=|submit/)
    globalThis.SpeechRecognition = class { constructor() { assert.fail('Микрофон при открытии') } }
    const supported = render()
    assert.match(supported, /Браузер может отправить речь/)
    assert.match(supported, /Продиктовать/)
    const preview = draft => renderToStaticMarkup(h(ReadyVoicePreview, {draft}))
    assert.match(preview(expected), /Порций: 3/)
    assert.match(preview(expected), /срок годности самостоятельно/)
    assert.match(preview({...expected,total_g:650}), /Порций: 4 · последняя 50 г/)
    const buttons = (supported + preview(expected)).match(/<button[^>]*>/g)
    assert.equal(buttons.length, 3)
    assert.ok(buttons.every(button => button.includes('type="button"')))
    assert.equal(requests.mock.callCount(), 0)
  } finally {
    delete globalThis.SpeechRecognition
    await vite.close()
  }
})
