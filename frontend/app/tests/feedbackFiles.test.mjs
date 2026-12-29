import test from 'node:test'
import assert from 'node:assert/strict'
import { attachmentError } from '../src/lib/feedbackFiles.js'
import { feedbackApi } from '../src/api/client.js'

test('PD-124: не обрезать список вложений молча, отдельно отклонять пустой или слишком большой файл', () => {
  const jpeg = {type:'image/jpeg',size:5*1024*1024}
  const chosen = [jpeg,jpeg]
  assert.equal(attachmentError(chosen,[jpeg]),'')
  assert.match(attachmentError(chosen,[jpeg,jpeg]),/трёх/)
  assert.match(attachmentError([],[{...jpeg,size:0}]),/пуст/)
  assert.match(attachmentError([],[{...jpeg,size:jpeg.size+1}]),/5 МБ/)
  assert.match(attachmentError([],[{...jpeg,type:'image/svg+xml'}]),/не добавлены/)
  assert.equal(chosen.length,2)
})

test('PD-124: форма отправляет только введённый текст и файлы, получает номер обращения', async t => {
  const request = t.mock.method(globalThis,'fetch',async (url,opts) => {
    assert.equal(url,'/api/feedback')
    assert.equal(opts.method,'POST')
    assert.deepEqual([...opts.body.keys()],['text','images'])
    assert.equal(opts.body.get('text'),'Нет суммы')
    assert.equal(opts.body.get('images').type,'image/png')
    return Response.json({id:42},{status:201})
  })
  const ticket = await feedbackApi.create('Нет суммы',[new Blob(['example'],{type:'image/png'})])
  assert.equal(ticket.id,42)
  assert.equal(request.mock.callCount(),1)
})
