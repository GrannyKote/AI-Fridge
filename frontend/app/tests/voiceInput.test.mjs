import { test } from 'node:test'
import assert from 'node:assert/strict'
import { startVoice, voiceSupported } from '../src/lib/voiceInput.js'
import { voiceProducts } from '../src/lib/voiceProducts.js'

test('Несколько продуктов, дробные числа и ручное уточнение без выдуманной меры', () => {
  const list = voiceProducts('Два литра молока и полкило риса, сыр 0,35 кг; яблоки 3 шт\nхлеб')
  assert.deepEqual(list.map(i => [i.name, i.quantity, i.unit]), [
    ['молоко',2,'л'],['рис',0.5,'кг'],['сыр',0.35,'кг'],['яблоки',3,'шт'],['хлеб',null,null],
  ])
  for (const text of ['вода 1 л 2 л','0,5 шт яйца','чай 2 пачки','три']) {
    assert.equal(voiceProducts(text)[0].quantity,null)
  }
  assert.throws(() => voiceProducts('рис;'.repeat(101)))
})

test('Одна запись, отмена и отказ в разрешении не подставляют товары', () => {
  let engine
  const texts = [], errors = []
  let ends = 0
  const callbacks = {onText:t=>texts.push(t), onError:e=>errors.push(e), onEnd:()=>ends++}
  assert.equal(voiceSupported(),false)
  startVoice(callbacks)
  assert.equal(ends,1)
  globalThis.webkitSpeechRecognition = class {
    start() { engine = this }
    abort() { this.onend() }
  }
  try {
    const cancel = startVoice(callbacks)
    assert.equal(engine.continuous,false)
    assert.equal(engine.lang,'ru-RU')
    cancel()
    engine.onresult({results:[[{transcript:'старое'}]]})
    startVoice(callbacks)
    engine.onerror({error:'not-allowed'})
    engine.onend()
    assert.match(errors.at(-1), /не разрешён/)
    startVoice(callbacks)
    engine.onresult({results:[[{transcript:'два литра молока'}]]})
    engine.onend()
    assert.deepEqual(texts,['два литра молока'])
    assert.equal(ends,4)
  } finally { delete globalThis.webkitSpeechRecognition }
})
