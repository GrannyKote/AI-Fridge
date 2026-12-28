import test from 'node:test'
import assert from 'node:assert/strict'
import { entryVariant, trackEntry } from '../src/lib/entryExperiment.js'

test('Варианты входа: разрешённые события без параметров адреса и без повторов', () => {
  const data = new Map()
  globalThis.sessionStorage = {getItem:k=>data.get(k),setItem:(k,v)=>data.set(k,v)}
  try {
    assert.equal(entryVariant('?variant=constructor'),null)
    assert.equal(entryVariant('?variant=stock&extra=x'),'stock')
    trackEntry('plan','view')
    trackEntry('plan','view')
    trackEntry('stock','other')
    trackEntry(null,'registered')
    assert.deepEqual([...data.keys()],['pd31:v1:plan:view'])
    assert.ok(Number.isFinite(Date.parse([...data.values()][0])))
  } finally { delete globalThis.sessionStorage }
  assert.doesNotThrow(() => trackEntry('plan','start'))
})
