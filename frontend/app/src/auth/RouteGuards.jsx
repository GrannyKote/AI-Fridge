import { Fragment } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { useAuth } from './useAuth.js'
import { adminHome, adminRoutes } from './adminAccess.js'
import { guestDestination } from './registration.js'
import { AuthLayout } from '../components/AuthLayout.jsx'
import { ReadyMeals } from '../components/ReadyMeals.jsx'

export function RequireUser({ children }) {
  const { user, isAuthenticated, isAdmin } = useAuth()

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />
  }

  if (isAdmin) {
    return <Navigate to={adminHome(user)} replace />
  }

  return <ReadyMeals groupId={user.groups?.[0]?.id} key={user.id + ':' + user.groups?.[0]?.id}>{children}</ReadyMeals>
}

export function RequireAdmin({ children }) {
  const { user, isAuthenticated, isAdmin } = useAuth()
  const { pathname } = useLocation()

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />
  }

  if (!isAdmin) {
    return <Navigate to="/" replace />
  }

  if (!adminRoutes(user).includes(pathname)) {
    return <Navigate to={adminHome(user)} replace />
  }

  return <Fragment key={user.id + ':' + user.admin_role}>{children}</Fragment>
}

export function RequireGuest({ children }) {
  const { isAuthenticated, user, inviteCode, signOut } = useAuth()
  const location = useLocation()
  if (!isAuthenticated) return children
  if (user.is_admin && !adminRoutes(user).length && location.pathname === '/login') {
    return (
      <AuthLayout title="Проверьте доступ" subtitle="Чтобы обновить права доступа, войдите в аккаунт заново.">
        <button type="button" className="btn btn--primary" onClick={signOut}>Войти заново</button>
      </AuthLayout>
    )
  }
  return <Navigate to={guestDestination(user, inviteCode, location)} replace />
}
