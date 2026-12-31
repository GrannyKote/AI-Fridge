import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { createElement as h } from 'react'
import { renderToStaticMarkup as render } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { createServer } from 'vite'

test('Набор в пилот: права, ограничения волны и подтверждение назначения', async t => {
  const vite = await createServer({
    configFile:false, envDir:false, appType:'custom', cacheDir:join(tmpdir(),'pd-pilot-recruitment'),
    server:{middlewareMode:true,hmr:false,ws:false}, optimizeDeps:{noDiscovery:true,include:[]},
    oxc:{jsx:{runtime:'automatic'}},
  })
  t.after(() => vite.close())
  const { default: Pilot } = await vite.ssrLoadModule('/src/pages/AdminPilotPage.jsx')
  const { AuthContext } = await vite.ssrLoadModule('/src/auth/authContext.js')
  const { RecruitmentControls, Screening, RecruitmentError } =
    await vite.ssrLoadModule('/src/components/PilotRecruitment.jsx')
  const page = (admin_role, is_admin = true) => render(h(MemoryRouter,
    {initialEntries:['/admin/pilot?wave=main']},
    h(AuthContext.Provider, {value:{user:{id:42, admin_role, is_admin}}}, h(Pilot))))
  assert.match(page('owner'), /Набор в текущую волну/)
  assert.doesNotMatch(page('owner', false), /Набор в текущую волну/)
  assert.doesNotMatch(page('analyst'), /Набор в текущую волну/)
  assert.match(page('analyst'), /менее 5 семей/)

  const current = {wave:'dry_run', version:'terms', build:'test'}
  const plan = {paused:false, assigned:1, target_n:3}
  const controls = changes => render(h(RecruitmentControls, {
    status:{current, writable:true, revision:'opaque', plan, ...changes},
  }))
  assert.match(controls({current:null}), /не настроена/)
  for (const state of [{current:{...current,wave:'main'}}, {current:{...current,wave:'preliminary'}},
    {writable:false}, {revision:''}]) {
    assert.match(controls(state), /Только просмотр/)
    assert.doesNotMatch(controls(state), /<input|<button/)
    assert.doesNotMatch(controls({...state,plan:null}), /Зафиксировать/)
  }
  assert.match(controls({plan:null}), /disabled="">Зафиксировать план/)
  assert.match(controls({plan:null}), /изменить N нельзя/)
  assert.match(controls(), /Свободно мест<\/dt><dd>2/)
  assert.match(controls(), /Проверить группу/)
  assert.match(controls(), /не заменяет согласие семьи и не запускает пилот/)
  assert.doesNotMatch(controls(), /Назначить профиль|Зафиксировать|opaque/)
  const paused = controls({plan:{...plan,paused:true}})
  assert.match(paused, /Снять паузу/)
  assert.doesNotMatch(paused, /group_id/)
  const full = controls({plan:{...plan,assigned:3}})
  assert.match(full, /Все места заняты/)
  assert.doesNotMatch(full, /group_id/)

  const screen = eligible => render(h(Screening, {groupId:23,
    check:{eligible, reason:'Группа не пуста.', login:'never-show'}}))
  assert.match(screen(false), /Группа не пуста/)
  assert.doesNotMatch(screen(false), /<button|checkbox|never-show/)
  assert.match(screen(true), /checkbox/)
  assert.match(screen(true), /disabled="">Назначить профиль группе № 23/)
  assert.doesNotMatch(screen(true), /never-show/)
  const conflict = render(h(RecruitmentError, {error:{status:409, detail:'План изменён.'}}))
  assert.match(conflict, /устаревшие данные.*План изменён.*повторите проверку/)
  assert.doesNotMatch(conflict, /<button|<input/)

  const { AuditEntry } = await vite.ssrLoadModule('/src/pages/AdminAuditPage.jsx')
  for (const action of ['status','plan','pause','resume','check','assign']) {
    const group = action === 'check' || action === 'assign'
    const html = render(h(AuditEntry, {item:{
      action:'admin_pilot_' + action, actor_role:'owner', actor_id:42,
      object_type:group ? 'group' : 'pilot', object_id:group ? 23 : null,
      reason:'work', result:'success', status_code:200, created_at:'2026-01-01T00:00:00Z',
    }}))
    assert.doesNotMatch(html, /Нет данных/)
    if (group) assert.match(html, /Группа № 23/)
  }
})

test('Набор: одна колонка по умолчанию и цвета текущей темы', () => {
  const css = readFileSync(new URL('../src/styles/pilotRecruitment.css', import.meta.url), 'utf8')
  const [narrow, wide] = css.split('@media (min-width: 700px)')
  assert.match(narrow, /grid-template-columns: minmax\(0, 1fr\);/)
  assert.match(narrow, /flex-wrap: wrap/)
  assert.match(narrow, /color: var\(--text\)/)
  assert.doesNotMatch(css, /#[0-9a-f]{3}/i)
  assert.match(wide, /grid-template-columns: minmax\(0, 1fr\) minmax\(0, 1fr\)/)
})
