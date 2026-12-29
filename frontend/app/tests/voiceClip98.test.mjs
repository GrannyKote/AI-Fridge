import test from 'node:test'
import assert from 'node:assert/strict'
import { captureClip, checkClip, clipWarning, recordingType } from '../src/lib/voiceClip.js'

test('Не угадываем намерение при ошибке распознавания и не предлагаем сохранять неясную фразу',()=>{
  assert.match(clipWarning('Симбона сиилмайлайкса.'),/Начните с действия/)
  assert.match(clipWarning('Купилитер Мокка, веги Сатейс'),/Проверьте расшифровку/)
  assert.match(clipWarning('Я не съел два яйца.'),/без отрицаний/)
  assert.equal(clipWarning('Сегодня съел два яйца.'),'')
  assert.equal(clipWarning('Купил литр молока и десять яиц.'),'')
})

class Recorder {
  static isTypeSupported(type) { return type==='audio/ogg;codecs=opus' }
  constructor(_,options) { this.mimeType=options.mimeType }
  start() { this.state='recording' }
  stop() {
    this.state='inactive'
    queueMicrotask(()=>{
      this.ondataavailable({data:new Blob(['sample'])})
      this.onstop()
    })
  }
}

const tick = ()=>new Promise(resolve=>setImmediate(resolve))

test('Only a bounded audio clip can be offered for preview',()=>{
  assert.equal(recordingType(Recorder),'audio/ogg;codecs=opus')
  assert.throws(()=>checkClip(new Blob([])),/пустая/)
  assert.throws(()=>checkClip(new Blob(['x'],{type:'video/mp4'})),/WebM/)
  assert.throws(()=>checkClip(new Blob([new Uint8Array(960*1024+1)],{type:'audio/wav'})),/960/)
  assert.ok(checkClip(new Blob(['x'],{type:'audio/webm;codecs=opus'})))
})

test('Stop releases microphone once and cancel discards even late chunks',async()=>{
  for (const action of ['stop','cancel']) {
    let stopped=0, started=0
    const clips=[]
    const media={getUserMedia:async()=>({getTracks:()=>[{stop(){stopped++}}]})}
    const controller=captureClip({media, Recorder,onStart:()=>started++,
      onError:assert.fail,onClip:clip=>clips.push(checkClip(clip))})
    await tick()
    assert.equal(started,1)
    assert.equal(clips.length,0)
    controller[action]()
    await tick()
    assert.equal(stopped,1)
    assert.equal(clips.length,action==='stop'?1:0)
  }
})

test('Permission after close releases tracks without starting recorder',async()=>{
  let stopped=0
  const media={getUserMedia:async()=>({getTracks:()=>[{stop(){stopped++}}]})}
  captureClip({media,Recorder,onStart:assert.fail,onError:assert.fail,onClip:assert.fail}).cancel()
  await tick()
  assert.equal(stopped,1)
})

test('Microphone denial leaves text and file choice available',async()=>{
  const media={getUserMedia:async()=>{throw new Error('Denied')}}
  let message
  captureClip({media,Recorder,onStart:assert.fail,onError:m=>{message=m},onClip:assert.fail})
  await tick()
  assert.match(message,/микрофону/)
})
