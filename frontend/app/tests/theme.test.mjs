import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { readTheme, resolveTheme, writeTheme } from '../src/theme/themeStore.js'

test('Без настройки фон белый даже на тёмном устройстве; явный выбор запоминается', t => {
  const original = Object.getOwnPropertyDescriptor(globalThis, 'localStorage')
  t.after(() => {
    if (original) Object.defineProperty(globalThis, 'localStorage', original)
    else delete globalThis.localStorage
  })
  const storage = new Map()
  Object.defineProperty(globalThis, 'localStorage', {
    configurable: true,
    value: { getItem: key => storage.get(key) ?? null, setItem: (key, value) => storage.set(key, value) },
  })
  assert.equal(resolveTheme(readTheme(), false), 'light')
  for (const theme of ['dark', 'system', 'light']) {
    writeTheme(theme)
    assert.equal(readTheme(), theme)
  }
  Object.defineProperty(globalThis, 'localStorage', { get() { throw Error('Недоступно') } })
  assert.equal(readTheme(), 'light')
})

test('Настройки: явная тема важнее системной, автоматическая повторяет выбор устройства', () => {
  assert.equal(resolveTheme('dark', true), 'dark')
  assert.equal(resolveTheme('light', false), 'light')
  assert.equal(resolveTheme('system', true), 'light')
  assert.equal(resolveTheme('system', false), 'dark')
})

function brightness(hex) {
  const [r, g, b] = hex.match(/[0-9a-f]{2}/gi).map(pair => {
    const channel = parseInt(pair, 16) / 255
    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

function colors(rule) {
  return Object.fromEntries(Array.from(rule.matchAll(/--([\w-]+):\s*(#[0-9a-f]{6});/gi), m => [m[1], m[2]]))
}

test('Дневная и ночная темы: контраст основного, вторичного и статусного текста не ниже 4,5:1', () => {
  const css = readFileSync(new URL('../src/index.css', import.meta.url), 'utf8')
  const light = colors(css.match(/:root\s*\{([^}]+)\}/)[1])
  const dark = { ...light, ...colors(css.match(/html\[data-theme='dark'\]\s*\{([^}]+)\}/)[1]) }
  assert.equal(light.bg, '#ffffff')
  for (const palette of [dark, light]) {
    const checkPair = (foreground, background) => {
      const a = brightness(palette[foreground])
      const b = brightness(palette[background])
      const ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
      assert.ok(ratio >= 4.5, foreground + ' / ' + background + ': ' + ratio)
    }
    for (const bg of ['bg', 'surface', 'surface-2']) {
      for (const fg of ['text', 'muted', 'red', 'yellow', 'accent-ink']) checkPair(fg, bg)
    }
    checkPair('on-accent', 'green')
  }
})
