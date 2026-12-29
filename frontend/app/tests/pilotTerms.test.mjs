import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'

test('Текст для участника совпадает с проектом PD-123 и не включает внутренний регламент', async () => {
  const [doc, ui] = await Promise.all(['../../../docs/22_PILOT_TERMS.md','../src/content/pilot-terms.md']
    .map(path => readFile(new URL(path,import.meta.url),'utf8')))
  assert.equal(doc.slice(doc.indexOf('## О проекте'),doc.indexOf('## Для команды:')).trim(),ui.trim())
  assert.match(ui,/pilot-draft-v2/)
  assert.match(ui,/Личный календарь доступен другим участникам семьи/)
  assert.match(ui,/Согласие на уведомления не является согласием на исследование/)
  assert.match(ui,/не форма юридического согласия/)
  assert.match(ui,/Отзыв не равен удалению/)
  assert.doesNotMatch(ui,/\bPD-124\b/)
})
