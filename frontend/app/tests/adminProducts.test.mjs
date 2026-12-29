import assert from 'node:assert/strict'
import test from 'node:test'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'
import { aliasEdit } from '../src/lib/adminProducts.js'

test('Справочник: разбор строки и проверка общей связи до подтверждения', async t => {
  const vite = await createServer({
    configFile: false, appType: 'custom', cacheDir: join(tmpdir(), 'pd-admin-products-tests'),
    server: { middlewareMode: true, hmr: false, ws: false }, optimizeDeps: { noDiscovery: true, include: [] },
    oxc: { jsx: { runtime: 'automatic' } },
  })
  t.after(() => vite.close())
  const { Recognition, AliasPreview } = await vite.ssrLoadModule('/src/pages/AdminProductsPage.jsx')
  const before = { candidates: [], original: 'Мол. проб. 2 × 0,5 л', status: 'unknown',
    amount: { count: 2, size: 0.5, unit: 'л', quantity: 1000, base_unit: 'мл' },
    aliases: [{ base_product_id: 8, variant_id: null }], stem_aliases: [{ base_product_id: 8, variant_id: 3 }] }
  const after = { ...before, status: 'ambiguous', candidates: [
    { name: 'Молоко 2,5%', category: 'Молочные', base_product_id: 8, variant_id: 3 },
    { name: 'Молоко', category: 'Молочные', base_product_id: 8, variant_id: null },
  ] }
  await t.test('Точное совпадение синонима не подменяется совпадением основы', () => {
    assert.equal(aliasEdit(before, 8, null).operation, 'remove')
    assert.equal(aliasEdit(before, 8, 3).operation, 'add')
    assert.equal(aliasEdit(before, 9, null).operation, 'add')
  })
  await t.test('Показаны размерность, упаковки и неопределённая единица', () => {
    assert.match(renderToStaticMarkup(h(Recognition, { result: before })), /2 × 0,5 л = 1\s?000 мл/)
    const empty = renderToStaticMarkup(h(Recognition, { result: { ...before, amount: null } }))
    assert.match(empty, /единица не определены/)
  })
  await t.test('Видны последствия и отдельное подтверждение отмены, а не служебные данные', () => {
    const preview = { before, after, key: 'мол проб', operation: 'add', base: 'Молоко', variant: 'Молоко 2,5%',
      count_before: 1, count_after: 2, ticket: 'never-display', actor: 'never-display' }
    const render = p => renderToStaticMarkup(h(AliasPreview, { preview: p }))
    const html = render(preview)
    assert.match(html, /Совпадений нет/)
    assert.match(html, /Несколько совпадений/)
    assert.match(html, /Молоко 2,5%/)
    assert.match(html, /Личные правила имеют приоритет/)
    assert.match(html, /Применить для всех/)
    assert.doesNotMatch(html, /never-display|Подтвердить отмену/)
    const undo = render({ ...preview, operation: 'remove', undo_of: 42 })
    assert.match(undo, /Отмена изменения № 42/)
    assert.match(undo, /Подтвердить отмену/)
    assert.doesNotMatch(undo, /Применить для всех/)
  })
})
