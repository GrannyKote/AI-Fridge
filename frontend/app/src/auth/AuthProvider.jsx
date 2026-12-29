import { useCallback, useEffect, useMemo, useState } from 'react'
import { authApi, setUnauthorizedHandler } from '../api/client.js'
import { AuthContext } from './authContext.js'
import { clearSession, readSession, writeSession, SESSION_KEY } from './sessionStore.js'
import { readInvitation, rememberFamily, restoreFamily, withActiveFamily } from '../lib/family.js'
import { leavePushProfile } from '../lib/preparedPush.js'

// Скрываем фрагмент до создания BrowserRouter. Код не попадает в хранилище сессии.
const initialInvite = typeof window === 'undefined' ? '' : readInvitation(window)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(readSession)
  const [inviteCode, setInviteCode] = useState(initialInvite)
  const dismissInvite = useCallback(() => setInviteCode(''), [])

  const signIn = useCallback(async (login, password) => {
    const account = restoreFamily(await authApi.login(login, password))
    leavePushProfile(readSession(), account)
    writeSession(account)
    setUser(account)
    return account
  }, [])

  const signUp = useCallback(async (login, password) => {
    const account = await authApi.register(login, password)
    leavePushProfile(readSession(), account)
    writeSession(account)
    setUser(account)
    return account
  }, [])

  const expire = useCallback(() => {
    leavePushProfile(readSession())
    clearSession()
    setUser(null)
  }, [])

  const signOut = useCallback(() => {
    dismissInvite()
    expire()
  }, [dismissInvite, expire])

  const switchFamily = useCallback((groups, id) => {
    if (!user || user.token !== readSession()?.token) throw new Error('Войдите в аккаунт заново')
    const account = withActiveFamily(user, groups, id)
    leavePushProfile(user, account)
    writeSession(account)
    rememberFamily(account)
    setUser(account)
  }, [user])

  useEffect(() => {
    function updateSession(event) {
      if (event.key !== null && event.key !== SESSION_KEY) return
      const next = readSession()
      leavePushProfile(user, next)
      setUser(next)
    }
    function receiveInvite() {
      const code = readInvitation(window)
      if (code) setInviteCode(code)
    }
    window.addEventListener('storage', updateSession)
    window.addEventListener('hashchange', receiveInvite)
    return () => {
      window.removeEventListener('storage', updateSession)
      window.removeEventListener('hashchange', receiveInvite)
    }
  }, [user])

  // Бэкенд ответил 401 — токен устарел, возвращаем пользователя на вход.
  useEffect(() => {
    setUnauthorizedHandler(expire)
    return () => setUnauthorizedHandler(null)
  }, [expire])

  const value = useMemo(
    () => ({
      user,
      isAuthenticated: Boolean(user),
      isAdmin: Boolean(user?.is_admin),
      signIn,
      signUp,
      signOut,
      switchFamily,
      inviteCode,
      dismissInvite,
    }),
    [user, signIn, signUp, signOut, switchFamily, inviteCode, dismissInvite],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
