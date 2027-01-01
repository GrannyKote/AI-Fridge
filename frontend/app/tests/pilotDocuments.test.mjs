import assert from 'node:assert/strict'
import test from 'node:test'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'
import { loadPilotDocuments } from '../src/api/pilotDocuments.js'

const codes = ['privacy', 'participation', 'research', 'F1', 'V1', 'M1', 'M2', 'M3']
const documents = codes.map(code => ({
  code, title: code, version: 'v1', available: code !== 'F1',
  text: code === 'F1' ? 'hidden' : '<b>пример</b>\nтекст',
}))

test('Публичный запрос не отправляет учётные данные, политика первая', async t => {
  const fetch = t.mock.method(globalThis, 'fetch', async () => Response.json({
    mode: 'disabled', version: 'v1', documents: documents.toReversed(),
  }))
  const signal = new AbortController().signal
  const data = await loadPilotDocuments(signal)
  assert.deepEqual(fetch.mock.calls[0].arguments, ['/api/pilot/documents', {
    credentials: 'omit', cache: 'no-store', referrerPolicy: 'no-referrer', signal,
  }])
  assert.deepEqual(data.documents.map(doc => doc.code), codes)
  fetch.mock.mockImplementation(async () => Response.json({ documents: [] }))
  await assert.rejects(loadPilotDocuments(signal), /Нет политики/)
  fetch.mock.mockImplementation(async () => new Response(null, { status: 503 }))
  await assert.rejects(loadPilotDocuments(signal), /Не удалось/)
})

test('Документы только для чтения: проект, тестовый и рабочий режимы', async () => {
  const vite = await createServer({
    configFile: false, envDir: false, appType: 'custom', server: { middlewareMode: true, hmr: false, ws: false },
    optimizeDeps: { noDiscovery: true, include: [] }, oxc: { jsx: { runtime: 'automatic' } },
  })
  try {
    const { PilotDocuments } = await vite.ssrLoadModule('/src/pages/PilotDocumentsPage.jsx')
    const render = mode => renderToStaticMarkup(h(PilotDocuments, { data: { mode, documents, version: 'v1' } }))
    const html = render('disabled')
    assert.match(html, /Проект документов.*Пилот отключён/)
    assert.match(html, /<details open=""><summary>privacy/)
    assert.match(html, /&lt;b&gt;пример&lt;\/b&gt;\nтекст/)
    assert.match(html, /Текст документа пока недоступен/)
    assert.doesNotMatch(html, /hidden|<button|<input|<form/)
    assert.match(render('dry_run'), /Тестовый режим/)
    assert.doesNotMatch(render('live'), /Проект документов|Тестовый режим|<button|<input|<form/)
  } finally { await vite.close() }
})
