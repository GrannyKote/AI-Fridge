import test from 'node:test'
import assert from 'node:assert/strict'
import { guestDestination } from '../src/auth/registration.js'

test('После регистрации пример доступен без запуска пилота или принятия приглашения', () => {
  const registration = {pathname:'/register', search:''}
  const plan = {...registration, search:'?variant=plan'}
  assert.equal(guestDestination({}, '', registration), '/settings#example')
  assert.equal(guestDestination({}, '', plan), '/shopping')
  assert.equal(guestDestination({}, '', {...registration, search:'?variant=stock'}), '/')
  assert.equal(guestDestination({}, 'invitation', plan), '/settings#family')
  assert.equal(guestDestination({id:1, is_admin:true, admin_role:'owner'}, 'invitation', registration), '/admin/overview')
  assert.equal(guestDestination({}, '', {pathname:'/login'}), '/')
  assert.equal(guestDestination({}, 'invitation', {pathname:'/login'}), '/settings#family')
})
