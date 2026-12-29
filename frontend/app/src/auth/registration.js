import { entryVariant } from '../lib/entryExperiment.js'
import { adminHome } from './adminAccess.js'

// Только отметка знакомства в этой вкладке, без ингредиентов и состояния примера.
const exampleKey = 'pd95:guest-example'
let openedHere = false

export function rememberGuestExample() {
  openedHere = true
  try { sessionStorage.setItem(exampleKey, '1') } catch { /* Закрытое хранилище. */ }
}

export function hasSeenGuestExample() {
  try { return sessionStorage.getItem(exampleKey) === '1' || openedHere }
  catch { return openedHere }
}

// Registration creates an ordinary account. An example is local onboarding,
// not consent, an invitation acceptance or the beginning of the study.
export function guestDestination(user, inviteCode, { pathname, search }) {
  if (user.is_admin) return adminHome(user)
  if (inviteCode) return '/settings#family'
  if (pathname !== '/register') return '/'
  const variant = entryVariant(search)
  if (variant === 'plan') return '/shopping'
  if (variant === 'stock') return '/'
  return hasSeenGuestExample() ? '/' : '/settings#example'
}
