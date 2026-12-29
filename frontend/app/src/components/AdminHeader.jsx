import { useAuth } from '../auth/useAuth.js'
import { roleName } from '../auth/adminAccess.js'
import { LogoutIcon } from './icons.jsx'
import { RecoveryCode } from './AccountRecovery.jsx'

export function AdminHeader() {
  const { user, signOut } = useAuth()

  return (
    <header className="app-header">
      <div className="topbar">
        <div className="admin-account">
          <strong className="topbar__name">{user.login}</strong>
          <span>{roleName(user.admin_role)} · № {user.id}</span>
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
      <RecoveryCode key={user.id} />
    </header>
  )
}
