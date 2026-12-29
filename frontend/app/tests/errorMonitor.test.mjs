import test from 'node:test'
import assert from 'node:assert/strict'
import { installErrorMonitor } from '../src/lib/errorMonitor.js'

test('Only fixed codes leave the page; no exception details, URL, body, cookie or token', async () => {
  const target = new EventTarget()
  const requests = []
  target.fetch = (...args) => { requests.push(args) }
  const monitor = installErrorMonitor(target)
  const confidential = 'DEMO user@example.invalid /families/42?code=mock'
  target.dispatchEvent(Object.assign(new Event('error'), { message: confidential, filename: confidential }))
  target.dispatchEvent(Object.assign(new Event('unhandledrejection'), { reason: new Error(confidential) }))
  await monitor.onUncaughtError(new Error(confidential), { componentStack: confidential })
  assert.deepEqual(requests.map(([, init]) => init.headers['X-PD-Error']), ['runtime', 'rejection', 'render'])
  for (const [url, init] of requests) {
    assert.equal(url, '/api/monitor/frontend')
    assert.deepEqual(Object.keys(init.headers), ['X-PD-Error'])
    assert.equal(init.method, 'POST')
    assert.equal(init.credentials, 'omit')
    assert.equal(init.mode, 'same-origin')
    assert.equal(init.referrerPolicy, 'no-referrer')
    assert.equal(init.redirect, 'error')
    assert.equal('body' in init, false)
    assert.ok(!JSON.stringify([url,init]).includes(confidential))
  }
})

test('One signal per category per minute even offline; disposal removes listeners', async () => {
  let clock = 0
  let calls = 0
  const target = new EventTarget()
  target.fetch = async () => { calls++; throw new Error('offline') }
  const monitor = installErrorMonitor(target, () => clock)
  target.dispatchEvent(new Event('error'))
  clock = 59_999
  target.dispatchEvent(new Event('error'))
  await monitor.onUncaughtError()
  await monitor.onUncaughtError()
  assert.equal(calls, 2)
  clock = 60_000
  target.dispatchEvent(new Event('error'))
  assert.equal(calls, 3)
  monitor.dispose()
  target.dispatchEvent(new Event('unhandledrejection'))
  assert.equal(calls, 3)
})
