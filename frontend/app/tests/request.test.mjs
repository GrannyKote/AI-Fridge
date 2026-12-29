import test from 'node:test'
import assert from 'node:assert/strict'
import { request } from '../src/api/client.js'

test('Синхронизация отличает отказ и устаревшую запись от недоступной сети', async t => {
  for (const status of [403,409]) {
    const fetch = t.mock.method(globalThis,'fetch',async () =>
      Response.json({detail:'Изменения не применены'}, {status}))
    await assert.rejects(request('/demo',{method:'POST',body:{}}), {status,message:'Изменения не применены'})
    assert.equal(fetch.mock.callCount(),1)
    fetch.mock.restore()
  }
  t.mock.method(globalThis,'fetch',async () => { throw Error('offline') })
  await assert.rejects(request('/demo',{method:'POST',body:{}}), e => !e.status && e.message.includes('недоступен'))
})
