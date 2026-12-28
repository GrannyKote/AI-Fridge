import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

test('Версия приложения согласована с lock-файлом', () => {
  const read = name => JSON.parse(readFileSync(new URL('../' + name, import.meta.url), 'utf8'))
  const manifest = read('package.json')
  const lock = read('package-lock.json')
  for (const item of [lock, lock.packages['']]) {
    assert.equal(item.version, manifest.version)
    assert.equal(item.name, manifest.name)
  }
})
