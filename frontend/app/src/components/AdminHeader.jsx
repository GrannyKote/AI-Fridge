import { useAuth } from '../auth/useAuth.js'
import { LogoutIcon } from './icons.jsx'
import { BrandLogo } from './BrandLogo.jsx'

export function AdminHeader() {
  const { user, signOut } = useAuth()

  return (
    <header className="app-header">
      <div className="topbar">
        <div className="topbar__identity">
          <BrandLogo className="topbar__logo" compact />
          <h1 className="topbar__name" title={user.login}>{user.login}</h1>
        </div>

        <div className="topbar__actions">
          <button
            className="icon-btn icon-btn--round"
            type="button"
            onClick={signOut}
            aria-label="Выйти из аккаунта"
          >
            <LogoutIcon />
          </button>
        </div>
      </div>
    </header>
  )
}
