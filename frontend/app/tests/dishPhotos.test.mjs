import { readFileSync } from 'node:fs'
import assert from 'node:assert/strict'
import test from 'node:test'
import { dishPhoto } from '../src/lib/dishPhotos.js'

test('Каждая иллюстрация доступна локально и содержит авторство и лицензию', () => {
  const photos = Array.from({length:500},(_,i) => dishPhoto(i+1)).filter(Boolean)
  assert.equal(photos.length,6)
  for (const photo of photos) {
    assert.ok(photo.author)
    assert.equal(new URL(photo.source).host,'commons.wikimedia.org')
    assert.ok(photo.terms.startsWith('https://creativecommons.org/licenses/'))
    const bytes = readFileSync(new URL('../public'+photo.src,import.meta.url))
    assert.equal(bytes.toString('ascii',8,12),'WEBP')
  }
})
