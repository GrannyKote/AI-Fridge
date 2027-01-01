import assert from 'node:assert/strict'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { createServer } from 'vite'
import { guestDestination, hasSeenGuestExample, rememberGuestExample } from '../src/auth/registration.js'

test('После гостевого примера нет повтора, приоритет приглашения и администратора сохранён', () => {
  const registration = { pathname:'/register', search:'' }
  assert.equal(hasSeenGuestExample(), false)
  assert.equal(guestDestination({}, '', registration), '/settings#example')
  rememberGuestExample()
  assert.equal(hasSeenGuestExample(), true)
  assert.equal(guestDestination({}, '', registration), '/')
  assert.equal(guestDestination({}, 'code', registration), '/settings#family')
  assert.equal(guestDestination({id:1, is_admin:true, admin_role:'owner'}, 'code', registration), '/admin/overview')
  assert.equal(guestDestination({}, '', {...registration, search:'?variant=plan'}), '/shopping')
})

test('Гостевой старт, локальный пример, прежние входы и отдельная кнопка в Настройках', async () => {
  const vite = await createServer({
    configFile:false, appType:'custom', cacheDir:join(tmpdir(),'pd-guest-tests'),
    server:{middlewareMode:true,hmr:false}, optimizeDeps:{noDiscovery:true,include:[]},
    oxc:{jsx:{runtime:'automatic'}},
  })
  try {
    const { EntryPage } = await vite.ssrLoadModule('/src/pages/EntryPage.jsx')
    const { MealExample } = await vite.ssrLoadModule('/src/components/MealExample.jsx')
    const render = (url, Component = EntryPage) => renderToStaticMarkup(
      h(MemoryRouter, {initialEntries:[url]}, h(Component)))
    const page = render('/')
    const copy = page.replace(/<[^>]*>/g, '')
    for (const phrase of ['Если планировать, то с ПродуктыДома', 'Начать с примера',
      'Для примера не нужна регистрация', 'Каша на три завтрака', '600 г',
      'Пример плана, если позволяет срок годности', 'Меню из запасов',
      'Общий список', 'Сроки под контролем', 'Сегодня 200 г', 'Завтра 200 г', 'Послезавтра 200 г']) {
      assert.ok(copy.includes(phrase), phrase)
    }
    assert.match(page, /href="\/login"[^>]*>Войти/)
    assert.match(page, /href="\/register"[^>]*>Создать аккаунт/)
    assert.match(page, /aria-haspopup="dialog"[^>]*>Начать с примера/)
    assert.doesNotMatch(page, /<dialog|<form/)
    const lesson = render('/#example')
    assert.match(lesson, /<dialog[^>]*aria-labelledby="example-title"/)
    assert.match(lesson, /Добавить в меню/)
    assert.match(lesson, /Пропустить/)
    assert.match(render('/start?variant=plan'), /href="\/register\?variant=plan"/)
    assert.match(render('/start?variant=stock'), /href="\/register\?variant=stock"/)
    const settings = render('/settings#example', MealExample)
    assert.match(settings, /aria-label="Пример"/)
    assert.match(settings, /Добавить в меню/)
    assert.doesNotMatch(settings, /Начать с примера|Создать аккаунт/)

    const { AuthContext } = await vite.ssrLoadModule('/src/auth/authContext.js')
    const { default: Login } = await vite.ssrLoadModule('/src/pages/LoginPage.jsx')
    const { default: Register } = await vite.ssrLoadModule('/src/pages/RegisterPage.jsx')
    const form = (Component, pathname, fromStart, inviteCode = '') => renderToStaticMarkup(
      h(MemoryRouter, {initialEntries:[{pathname, state:{fromStart}}]},
        h(AuthContext.Provider, {value:{inviteCode}}, h(Component))))
    assert.match(form(Login, '/login', true), /class="auth__back" href="\/"/)
    assert.match(form(Register, '/register', true), /class="auth__back" href="\/"/)
    assert.doesNotMatch(form(Login, '/login', false), /auth__back/)
    assert.doesNotMatch(form(Login, '/login', true, 'invitation'), /auth__back/)
    assert.match(form(Register, '/register', true, 'invitation'), /проверить приглашение в семью/)
    for (const html of [page, render('/start?variant=plan'), form(Login, '/login'), form(Register, '/register')]) {
      assert.match(html, /href="\/privacy"[^>]*>Политика конфиденциальности и условия пилота/)
    }
  } finally { await vite.close() }
})
