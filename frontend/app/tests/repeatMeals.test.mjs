import test from 'node:test'
import assert from 'node:assert/strict'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { createServer } from 'vite'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

test('Повтор: пустой срок, исходные веса, без старых назначений и отметок', async () => {
  const vite = await createServer({
    configFile:false, appType:'custom', cacheDir:join(tmpdir(),'pd-repeat-tests'),
    server:{middlewareMode:true,hmr:false}, optimizeDeps:{noDiscovery:true,include:[]},
    oxc:{jsx:{runtime:'automatic'}},
  })
  try {
    const {Leftovers, ReadyForm} = await vite.ssrLoadModule('/src/components/Leftovers.jsx')
    const {ReadyContext} = await vite.ssrLoadModule('/src/lib/useReadyMeals.js')
    const initial = {id:7, name:'Каша', total_g:525, serving_g:200, best_before:'2099-01-01',
      daily:3, allocations:[{user_id:22, daily:3, slot:'Обед'}], saved_by_reminder:true}
    const form = renderToStaticMarkup(h(ReadyForm, {groupId:1, initial}))
    assert.match(form, /Повторить блюдо/)
    assert.match(form, /Заполнить голосом или текстом/)
    assert.match(form, /value="Каша"/)
    assert.match(form, /Порций: 3 · по плану дней: 3 · последняя порция 125 г/)
    assert.match(form, /<input [^>]*name="best_before"[^>]*>/)
    const date = form.match(/<input [^>]*name="best_before"[^>]*>/)[0]
    assert.ok(date.includes('required') && date.includes('value=""'))
    assert.doesNotMatch(form, /2099-01-01|Кому запланировать|Без напоминания/)
    assert.match(form, /type="button">Отмена/)
    const value = {today:'2026-12-31', items:[{row:{id:7,name:'Каша',remaining:1},days:[]}]}
    const menu = renderToStaticMarkup(h(MemoryRouter, {initialEntries:['/menu?ready=1#prepared-7']},
      h(ReadyContext.Provider, {value}, h(Leftovers, {groupId:1}))))
    assert.match(menu, /Повторить блюдо из недавних/)
    assert.match(menu, /<article [^>]*id="prepared-7"[^>]*tabindex="-1"/i)
    assert.doesNotMatch(menu, /Добавить в календарь/)
    const after = {today:value.today, items:[], activity:[
      {id:7,name:'Каша',eaten_today:2,discarded_today:1,remaining:0},
    ]}
    const closed = renderToStaticMarkup(h(MemoryRouter, {initialEntries:['/menu?ready=1']},
      h(ReadyContext.Provider, {value:after}, h(Leftovers, {groupId:1}))))
    assert.match(closed, /Сегодня отметили/)
    assert.match(closed, /Съели: 2 порц. · Выбросили: 1 порц./)
    assert.match(closed, /Каша/)
    assert.doesNotMatch(closed, /id="prepared-7"|Что уже есть в холодильнике/)
  } finally { await vite.close() }
})
