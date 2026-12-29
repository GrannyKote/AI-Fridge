import { entryVariant } from '../lib/entryExperiment.js'

// Registration creates an ordinary account. An example is local onboarding,
// not consent, an invitation acceptance or the beginning of the study.
export function guestDestination({ is_admin }, inviteCode, { pathname, search }) {
  if (is_admin) return '/admin/news'
  if (inviteCode) return '/settings#family'
  if (pathname !== '/register') return '/'
  const variant = entryVariant(search)
  if (variant === 'plan') return '/shopping'
  if (variant === 'stock') return '/'
  return '/settings#example'
}
